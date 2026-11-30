import json

import pytest

from pickplace.remote.protocol import (
    AckMsg, ControlsMsg, EventMsg, HelloMsg, PingMsg, ProtocolError, error_msg, pack_frame, parse_client_message,
    role_msg, scene_msg, state_msg, unpack_frame,
)

MAX = 4096


def parse(obj):
    return parse_client_message(json.dumps(obj), MAX)


def test_valid_messages_parse():
    assert isinstance(parse({"v": 1, "type": "hello", "token": "abc", "client": "web/1.0"}), HelloMsg)
    msg = parse({"type": "controls", "seq": 412, "t": 1732861234567, "held": ["forward", "up"]})
    assert isinstance(msg, ControlsMsg) and msg.held == ("forward", "up")
    assert isinstance(parse({"type": "event", "seq": 413, "name": "toggle_gripper"}), EventMsg)
    assert parse({"type": "event", "seq": 414, "name": "speed", "value": 2}).value == 2
    assert isinstance(parse({"type": "ping", "t": 1.5}), PingMsg)
    assert isinstance(parse({"type": "ack", "seq": 9}), AckMsg)
    assert parse({"v": 1, "type": "hello", "acks": True}).acks
    assert parse({"v": 1, "type": "hello", "resume": "0123456789abcdef0123"}).resume == "0123456789abcdef0123"


@pytest.mark.parametrize("obj,code", [
    ({"type": "controls", "seq": 1, "held": ["jump"]}, "invalid_message"),            # unknown control
    ({"type": "controls", "seq": 1, "held": ["up", "up"]}, "invalid_message"),        # duplicates
    ({"type": "controls", "seq": -1, "held": []}, "invalid_message"),
    ({"type": "event", "seq": 1, "name": "self_destruct"}, "invalid_message"),
    ({"type": "event", "seq": 1, "name": "speed"}, "invalid_message"),                # speed needs a value
    ({"type": "event", "seq": 1, "name": "speed", "value": 7}, "invalid_message"),
    ({"type": "shell", "cmd": "rm -rf /"}, "invalid_message"),                         # no such message
    ({"type": "controls", "seq": 1, "held": [], "extra": 1}, "invalid_message"),      # unknown fields rejected
    ({"v": 2, "type": "hello"}, "version_mismatch"),
    ({"v": 1, "type": "hello", "resume": "short"}, "invalid_message"),                  # tab ids are 16+ chars
    ({"v": 1, "type": "hello", "resume": "x" * 20 + "<script>"}, "invalid_message"),
])
def test_invalid_messages_rejected_with_a_code(obj, code):
    with pytest.raises(ProtocolError) as exc:
        parse(obj)
    assert exc.value.code == code


def test_size_cap_and_binary_and_garbage():
    with pytest.raises(ProtocolError, match="too_large"):
        parse_client_message(json.dumps({"type": "ping", "t": 1, "pad": "x" * MAX}), MAX)
    with pytest.raises(ProtocolError, match="binary_not_allowed"):
        parse_client_message(b"\x00\x01", MAX)
    with pytest.raises(ProtocolError, match="invalid_message"):
        parse_client_message("{not json", MAX)


def test_frame_packing_round_trips_big_endian():
    data = pack_frame(7, 2**32 + 5, b"\xff\xd8jpeg")
    assert data[0] == 0x01 and data[1:5] == (7).to_bytes(4, "big")
    assert unpack_frame(data) == (7, 5, b"\xff\xd8jpeg")            # seq wraps at 32 bits


def test_server_messages_are_compact_json():
    assert json.loads(role_msg("spectator")) == {"type": "role", "role": "spectator"}
    assert json.loads(state_msg({"gripper": "open"})) == {"type": "state", "gripper": "open"}
    assert json.loads(error_msg("bad_token")) == {"type": "error", "code": "bad_token"}


def test_hello_picks_a_view_and_a_3d_view_acknowledges_states():
    assert parse({"v": 1, "type": "hello"}).view == "video"                 # pages from before: video, as ever
    assert parse({"v": 1, "type": "hello", "view": "3d"}).view == "3d"
    with pytest.raises(ProtocolError) as err:
        parse({"v": 1, "type": "hello", "view": "4k"})
    assert err.value.code == "invalid_message"
    assert parse({"type": "ack", "seq": 9}).of == "frame"
    assert parse({"type": "ack", "seq": 1031, "of": "state"}).of == "state"
    assert json.loads(scene_msg({"links": ["panda_link0"]})) == {"type": "scene", "links": ["panda_link0"]}


def test_watch_the_ai_messages():
    from pickplace.remote.protocol import CameraMsg

    assert parse({"type": "event", "seq": 5, "name": "autopilot"}).name == "autopilot"
    assert parse({"type": "camera", "on": True}) == CameraMsg(type="camera", on=True)
    assert parse({"type": "ack", "seq": 40, "of": "camera"}).of == "camera"
    for bad in ({"type": "camera"}, {"type": "camera", "on": "yes please"}, {"type": "camera", "on": True, "fps": 60}):
        with pytest.raises(ProtocolError) as err:
            parse(bad)
        assert err.value.code == "invalid_message"


def test_camera_frames_carry_their_overlay_and_are_not_video_frames():
    from pickplace.remote.protocol import pack_camera, unpack_camera

    overlay = {"size": [320, 240], "box": [[1.5, 2.0], [3.0, 2.0], [3.0, 4.0], [1.5, 4.0]], "cube": "seen"}
    data = pack_camera(2**32 + 3, overlay, b"\xff\xd8jpeg")
    assert data[0] == 0x02 and data[1:5] == (3).to_bytes(4, "big")
    assert unpack_camera(data) == (3, overlay, b"\xff\xd8jpeg")
    with pytest.raises(ProtocolError):
        unpack_frame(data)                                  # an older page's parser refuses it: it skips the message
    with pytest.raises(ProtocolError):
        unpack_camera(pack_frame(1, 1, b"jpeg"))
