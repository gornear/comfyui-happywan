import json
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parent.parent / "workflow" / "qwen-image-3.5-to-image.json"


def _load():
    return json.loads(WORKFLOW.read_text(encoding="utf-8"))


def test_workflow_file_exists_and_is_valid_json():
    assert WORKFLOW.exists()
    data = _load()
    assert data["version"] == 0.4


def test_workflow_links_the_image_output_to_the_save_node():
    data = _load()
    node = next(n for n in data["nodes"] if n["type"] == "HappyWan_QwenImage")
    save = next(n for n in data["nodes"] if n["type"] == "SaveImageAdvanced")
    image_output = next(o for o in node["outputs"] if o["name"] == "image")
    assert image_output["links"], "the image output must be linked"
    link = next(l for l in data["links"] if l[0] == image_output["links"][0])
    assert link[3] == save["id"], "the link must end at the save node"
    assert link[4] == 0, "the link must land on the save node's images input"


def test_workflow_nodes_carry_the_pack_aux_id():
    data = _load()
    node = next(n for n in data["nodes"] if n["type"] == "HappyWan_QwenImage")
    assert node["properties"]["aux_id"] == "comfyui-happywan.git"
    save = next(n for n in data["nodes"] if n["type"] == "SaveImageAdvanced")
    assert save["properties"]["cnr_id"] == "comfy-core"
    note = next(n for n in data["nodes"] if n["type"] == "MarkdownNote")
    assert "aux_id" not in note["properties"]


def test_note_mentions_the_reference_image_mode():
    data = _load()
    note = next(n for n in data["nodes"] if n["type"] == "MarkdownNote")
    text = note["widgets_values"][0]
    assert "reference_image_1" in text
    assert "LoadImage" in text


def test_widget_values_map_to_the_schema_widget_order():
    import sys
    from pathlib import Path

    parent = str(Path(__file__).resolve().parent.parent.parent)
    if parent not in sys.path:
        sys.path.insert(0, parent)
    import importlib

    package = importlib.import_module("comfyui-happywan")
    cls = package.NODE_CLASS_MAPPINGS["HappyWan_QwenImage"]
    info = cls.define_schema().get_v1_info(cls)
    order = info.input_order["required"] + info.input_order["optional"]
    # The Autogrow slot is not a widget, so it takes no widgets_values entry.
    widgets = [name for name in order if name != "reference_images"]

    data = _load()
    node = next(n for n in data["nodes"] if n["type"] == "HappyWan_QwenImage")
    assert len(node["widgets_values"]) == len(widgets)
    assert node["widgets_values"][widgets.index("timeout")] == 300
    assert node["widgets_values"][widgets.index("consistent_edit")] is True
    assert node["widgets_values"][widgets.index("aspect_ratio")] == "16:9"


def test_only_linkable_inputs_are_listed():
    data = _load()
    node = next(n for n in data["nodes"] if n["type"] == "HappyWan_QwenImage")
    # Widgets come from the schema; the inputs array lists only linkable slots.
    assert [i["name"] for i in node["inputs"]] == [
        "reference_images",
        "reference_images.reference_image_0",
    ]


def test_workflow_has_the_query_node_and_task_list():
    data = _load()
    types = {n["type"] for n in data["nodes"]}
    assert "HappyWan_QwenQueryTask" in types
    assert "HappyWan_TaskList" in types


def test_workflow_filename_chain_joins_prefix_scene_and_task_id():
    data = _load()
    node = next(n for n in data["nodes"] if n["type"] == "HappyWan_QwenImage")
    texts = next(n for n in data["nodes"] if n["type"] == "ArkSD_Texts")
    save = next(n for n in data["nodes"] if n["type"] == "SaveImageAdvanced")
    # The task_id output feeds ArkSD_Texts, which feeds the save node's prefix.
    task_id_output = next(o for o in node["outputs"] if o["name"] == "task_id")
    assert task_id_output["links"], "the task_id output must be linked"
    link = next(l for l in data["links"] if l[0] == task_id_output["links"][0])
    assert link[3] == texts["id"]
    prefix_link = next(l for l in data["links"] if l[3] == save["id"] and l[4] == 1)
    assert prefix_link[1] == texts["id"]


def test_workflow_note_names_the_arksd_pack():
    data = _load()
    note = next(n for n in data["nodes"] if n["type"] == "MarkdownNote")
    text = note["widgets_values"][0]
    assert "comfyui-arksd" in text


def test_every_pack_node_carries_named_widget_values():
    import sys
    from pathlib import Path

    parent = str(Path(__file__).resolve().parent.parent.parent)
    if parent not in sys.path:
        sys.path.insert(0, parent)
    import importlib

    package = importlib.import_module("comfyui-happywan")
    data = _load()
    for node in data["nodes"]:
        cls = package.NODE_CLASS_MAPPINGS.get(node["type"])
        if cls is None:
            continue
        info = cls.define_schema().get_v1_info(cls)
        order = info.input_order.get("required", []) + info.input_order.get("optional", [])
        widgets = [name for name in order if name != "reference_images"]
        named = node.get("widgets_values_named")
        assert named is not None, f"{node['type']} has no widgets_values_named"
        assert set(named) == set(widgets), f"{node['type']} named values do not match its schema"
