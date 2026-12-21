"""E0: the reused live code reaches the simulator only through the adapted scene, controller and camera."""

from pickplace_abcd import boundary


def test_e0_no_pybullet_bypass():
    result = boundary.scan()
    assert result.clean, f"PyBullet called outside the adapters: live {result.bypasses}, own {result.own_bypasses}"


def test_e0_scan_reaches_the_reused_modules():
    reached = set(boundary.scan().reached)
    # The env, the pipelines and both supervisors are what the stations reuse; teleop (the live web app) is not
    # followed: manual control takes only its pure input mapping (boundary.LIVE_PURE).
    assert {"env", "env_place", "pipeline", "pick_recovery", "place_recovery", "sim", "kinematics", "camera"} <= reached
    assert "teleop" not in reached


def test_e0_only_the_pure_teleop_names_may_be_imported(tmp_path, monkeypatch):
    own = tmp_path / "own"
    own.mkdir()
    (own / "manual.py").write_text("from pickplace.teleop import TeleopState, to_action\n")
    monkeypatch.setattr(boundary, "OWN_PACKAGE", own)
    assert boundary.scan().clean and "teleop" not in boundary.scan().reached
    (own / "sneaky.py").write_text("from pickplace.teleop import TeleopSession\n")
    result = boundary.scan()
    assert "sneaky: teleop.TeleopSession" in result.own_bypasses and not result.clean
    (own / "sneaky.py").write_text("import pickplace.teleop\n")
    assert "sneaky: teleop.*" in boundary.scan().own_bypasses


def test_e0_detects_a_bypass(tmp_path, monkeypatch):
    fake = tmp_path / "pickplace"
    fake.mkdir()
    (fake / "env.py").write_text("from .helper import x\n")
    (fake / "helper.py").write_text("import pybullet as p\nx = 1\n")
    own = tmp_path / "own"
    own.mkdir()
    (own / "env.py").write_text("from pickplace.env import thing\n")
    (own / "sneaky.py").write_text("import pybullet\n")
    monkeypatch.setattr(boundary, "LIVE_PACKAGE", fake)
    monkeypatch.setattr(boundary, "OWN_PACKAGE", own)
    monkeypatch.setattr(boundary, "LIVE_SCRIPTS", ())
    result = boundary.scan()
    assert result.bypasses == ("helper",)
    assert result.own_bypasses == ("sneaky",)
    assert not result.clean
