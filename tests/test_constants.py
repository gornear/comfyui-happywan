from nodes import constants


def test_models_cover_both_happywan_ids():
    assert set(constants.MODELS) == {"happywan", "happywan-prime"}
    for spec in constants.MODELS.values():
        assert spec.model_id in {"happywan", "happywan-prime"}


def test_default_region_is_beijing_and_in_regions():
    assert constants.DEFAULT_REGION == "cn-beijing"
    assert constants.DEFAULT_REGION in constants.REGIONS


def test_regions_map_to_host_suffixes():
    assert constants.REGIONS["cn-beijing"] == "cn-beijing"
    assert constants.REGIONS["cn-hongkong"] == "cn-hongkong"


def test_media_limits_match_the_api():
    assert constants.IMAGE_MAX_BYTES == 30 * 1024 * 1024
    assert constants.IMAGE_MIN_EDGE == 240
    assert constants.IMAGE_MAX_EDGE == 8000
    assert constants.IMAGE_MAX_RATIO == 8.0
    assert constants.AUDIO_MAX_BYTES == 15 * 1024 * 1024
    assert constants.DURATION_MIN == 2
    assert constants.DURATION_MAX == 45
    assert constants.MAX_IMAGES == 50
    assert constants.MAX_VIDEOS == 10
    assert constants.MAX_AUDIOS == 10


def test_enums_match_the_api():
    assert constants.RESOLUTIONS == ["480P", "720P", "1080P", "4K"]
    assert constants.RATIOS == ["adaptive", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16", "UHD", "DCI"]
    assert constants.REFERENCE_TASK_TYPES == ("reference", "edit", "extend")
    assert constants.OUTPUT_FORMATS == ["mp4", "mov"]


def test_4k_values_are_present():
    assert constants.RESOLUTIONS == ["480P", "720P", "1080P", "4K"]
    assert constants.RATIOS == [
        "adaptive", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16", "UHD", "DCI",
    ]
    assert constants.DYNAMIC_RANGES == ["sdr", "hdr"]
    assert constants.FOUR_K == "4K"
    assert constants.FOUR_K_RATIOS == ("UHD", "DCI")
    assert constants.HDR == "hdr"
    assert constants.FOUR_K_MODEL == "happywan-prime"


def test_happyshrimp_values_are_present():
    assert constants.MUSIC_MODEL == "happyshrimp-2.0"
    assert constants.MUSIC_REGION == "cn-beijing"
    assert constants.MAX_REF_AUDIOS == 3
    assert constants.REF_AUDIO_MAX_BYTES == 25 * 1024 * 1024
    assert constants.REF_AUDIO_MIN_BYTES == 320 * 1024
    assert constants.REF_AUDIO_MIN_SECONDS == 10
    assert constants.REF_AUDIO_MAX_SECONDS == 600
    assert constants.MUSIC_SAMPLE_RATE == 44100
    assert constants.MP3_BITRATE == 192000
