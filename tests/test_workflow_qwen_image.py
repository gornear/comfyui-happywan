import json
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parent.parent / "workflow" / "qwen-image-3.5-to-image.json"


def _load():
    return json.loads(WORKFLOW.read_text(encoding="utf-8"))


def test_workflow_file_exists_and_is_valid_json():
    assert WORKFLOW.exists()
    data = _load()
    assert data["version"] == 0.4


def test_workflow_has_the_three_expected_nodes():
    data = _load()
    types = {n["type"] for n in data["nodes"]}
    assert types == {"HappyWan_QwenImage", "SaveImageAdvanced", "MarkdownNote"}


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
