"""E0: the reused live code reaches the simulator only through the adapted scene, controller and camera."""

from pickplace_abcd import boundary


def test_e0_no_pybullet_bypass():
    result = boundary.scan()
    assert result.clean, f"PyBullet called outside the adapters: live {result.bypasses}, own {result.own_bypasses}"


def test_e0_scan_reaches_the_reused_modules():
    reached = set(boundary.scan().reached)
    # The env, the pipelines and both supervisors are what the stations reuse; teleop (the live web app) is not.
    assert {"env", "env_place", "pipeline", "pick_recovery", "place_recovery", "sim", "kinematics", "camera"} <= reached
    assert "teleop" not in reached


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
