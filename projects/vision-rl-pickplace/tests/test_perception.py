import numpy as np
import pytest

from pickplace.camera import Intrinsics, RGBDCamera
from pickplace.perception import ColorObjectDetector, Detection, ObjectStateEstimator, deproject
from pickplace.utils import transform_points, wrap_to_quarter_turn


def test_deproject_principal_point():
    K = Intrinsics(fx=300, fy=300, cx=160, cy=120, width=320, height=240)
    np.testing.assert_allclose(deproject(160, 120, 0.7, K), [0, 0, 0.7])
    np.testing.assert_allclose(deproject(460, 120, 1.0, K), [1.0, 0, 1.0])


@pytest.mark.parametrize("bad", [0.0, -1.0, np.nan])
def test_deproject_rejects_invalid_depth(bad):
    K = Intrinsics(300, 300, 160, 120, 320, 240)
    with pytest.raises(ValueError):
        deproject(10, 10, bad, K)


def test_camera_extrinsics_project_world_origin_to_image_centre(cfg, scene):
    cam = RGBDCamera(cfg.camera, scene.client)
    target = np.array(cfg.camera.target)
    p_cam = transform_points(np.linalg.inv(cam.T_world_cam), target)
    K = cam.intrinsics
    u, v = K.fx * p_cam[0] / p_cam[2] + K.cx, K.fy * p_cam[1] / p_cam[2] + K.cy
    assert abs(u - K.cx) < 1e-6 and abs(v - K.cy) < 1e-6


def test_metric_depth_matches_floor_distance(cfg, scene):
    scene.place_object(np.array([5.0, 5.0]), 0.0)  # move the cube out of view
    frame = RGBDCamera(cfg.camera, scene.client).capture()
    centre = frame.depth[cfg.camera.height // 2, cfg.camera.width // 2]
    assert centre == pytest.approx(cfg.camera.eye[2], abs=2e-3)


def test_no_detection_on_empty_scene(cfg, scene):
    scene.place_object(np.array([5.0, 5.0]), 0.0)
    cam = RGBDCamera(cfg.camera, scene.client)
    f = cam.capture()
    assert ColorObjectDetector(cfg.perception).detect(f.rgb, f.depth, cam.intrinsics, cam.T_world_cam) is None


def test_localisation_accuracy(cfg, scene):
    cam = RGBDCamera(cfg.camera, scene.client)
    det = ColorObjectDetector(cfg.perception)
    rng = np.random.default_rng(42)
    for _ in range(15):
        scene.randomize_object(rng)
        scene.step(30)
        truth = scene.object_state()
        f = cam.capture()
        d = det.detect(f.rgb, f.depth, cam.intrinsics, cam.T_world_cam)
        assert d is not None
        top = truth.position + [0, 0, cfg.object.size / 2]
        assert np.linalg.norm(d.position - top) < 0.005          # < 5 mm
        assert abs(wrap_to_quarter_turn(d.yaw - truth.yaw)) < np.deg2rad(6)


SIZE = 0.04


def _det(xyz_top, area):
    return Detection((0.0, 0.0), np.asarray(xyz_top, float), 0.0, area, np.zeros((1, 1), bool))


def _estimator():
    return ObjectStateEstimator(object_size=SIZE, min_area_px=10, min_area_ratio=0.8)


def test_estimator_converts_top_face_to_centre_and_holds_when_unseen():
    est = _estimator()
    far_ee, open_w = np.array([0.5, 0.0, 0.3]), 0.08
    pos = est.update(_det([0.5, 0.1, SIZE], 300), far_ee, open_w, gripper_closed=False)
    np.testing.assert_allclose(pos, [0.5, 0.1, SIZE / 2])
    held = est.update(None, far_ee, open_w, gripper_closed=False)
    np.testing.assert_allclose(held, pos)
    assert est.frames_since_detection == 1


def test_estimator_rejects_partially_occluded_detection():
    est = _estimator()
    ee = np.array([0.5, 0.0, 0.3])
    est.update(_det([0.5, 0.1, SIZE], 300), ee, 0.08, False)
    pos = est.update(_det([0.52, 0.1, SIZE], 150), ee, 0.08, False)   # half the cube hidden
    np.testing.assert_allclose(pos, [0.5, 0.1, SIZE / 2])
    pos = est.update(_det([0.51, 0.1, SIZE], 280), ee, 0.08, False)   # mostly visible again
    np.testing.assert_allclose(pos, [0.51, 0.1, SIZE / 2])


def test_estimator_follows_end_effector_while_holding_and_drops_on_release():
    est = _estimator()
    est.update(_det([0.5, 0.1, SIZE], 300), np.array([0.5, 0.0, 0.3]), 0.08, False)
    grasp_ee = np.array([0.505, 0.1, 0.02])
    est.update(None, grasp_ee, gripper_width=SIZE, gripper_closed=True)   # first contact
    assert not est.attached                                               # not yet confirmed
    est.update(None, grasp_ee, gripper_width=SIZE, gripper_closed=True)   # fingers settled
    assert est.attached
    lifted = est.update(None, grasp_ee + [0.0, 0.0, 0.1], SIZE, True)
    np.testing.assert_allclose(lifted, [0.5, 0.1, SIZE / 2 + 0.1])     # rigid offset kept
    released = est.update(None, grasp_ee + [0.0, 0.0, 0.1], 0.08, False)
    assert not est.attached
    np.testing.assert_allclose(released, [0.5, 0.1, SIZE / 2])         # falls back onto the table


def test_self_centring_gripper_holds_the_object_on_the_hand_centre_line():
    """With centre_on_grasp, the horizontal offset seen at first contact is dropped (a coupled
    gripper slides the object to its centre while closing); the vertical offset is kept."""
    est = ObjectStateEstimator(object_size=SIZE, min_area_px=10, min_area_ratio=0.8, centre_on_grasp=True)
    est.update(_det([0.5, 0.1, SIZE], 300), np.array([0.5, 0.0, 0.3]), 0.08, False)
    grasp_ee = np.array([0.505, 0.1, 0.025])                              # 5 mm off in x, 5 mm high
    est.update(None, grasp_ee, gripper_width=SIZE, gripper_closed=True)
    est.update(None, grasp_ee, gripper_width=SIZE, gripper_closed=True)
    assert est.attached
    lifted = est.update(None, grasp_ee + [0.0, 0.0, 0.1], SIZE, True)
    np.testing.assert_allclose(lifted, [0.505, 0.1, SIZE / 2 + 0.1])     # centred in x, contact z kept


@pytest.mark.parametrize("ee,widths", [
    ([0.5, 0.1, 0.25], [SIZE, SIZE]),                  # closed on something far from the object
    ([0.5, 0.1, 0.02], [0.002, 0.002]),                # at the object, closed on nothing
    ([0.5, 0.1, 0.02], [0.65 * SIZE, 0.65 * SIZE]),    # pinching a corner: not a stable grasp
    ([0.5, 0.1, 0.02], [0.9 * SIZE, 1.1 * SIZE]),      # fingers still moving: slipping
])
def test_estimator_does_not_attach_without_evidence_of_a_grasp(ee, widths):
    est = _estimator()
    est.update(_det([0.5, 0.1, SIZE], 300), np.array([0.5, 0.0, 0.3]), 0.08, False)
    for w in widths:
        est.update(None, np.array(ee), w, gripper_closed=True)
    assert not est.attached


def test_estimator_validates_ratio():
    with pytest.raises(ValueError):
        ObjectStateEstimator(SIZE, 10, 0.0)


def test_estimator_attaches_to_a_cube_held_across_its_diagonal():
    est = _estimator()
    est.update(_det([0.5, 0.1, SIZE], 300), np.array([0.5, 0.0, 0.3]), 0.08, False)
    for _ in range(2):
        est.update(None, np.array([0.5, 0.1, 0.03]), gripper_width=SIZE * np.sqrt(2), gripper_closed=True)
    assert est.attached


def test_world_to_pixel_inverts_pixel_to_world(cfg):
    from pickplace.perception import pixel_to_world, world_to_pixel

    cam = RGBDCamera(cfg.camera, client=0)          # intrinsics and extrinsics only: no rendering
    for u, v, depth in [(160.0, 120.0, 0.7), (12.5, 200.25, 0.75), (300.0, 3.0, 0.5)]:
        point = pixel_to_world(u, v, depth, cam.intrinsics, cam.T_world_cam)
        assert world_to_pixel(point, cam.intrinsics, cam.T_world_cam) == pytest.approx((u, v), abs=1e-9)
    behind = np.array(cfg.camera.eye) + np.array([0.0, 0.0, 0.5])   # above an overhead camera
    assert world_to_pixel(behind, cam.intrinsics, cam.T_world_cam) is None


# ------------------------------------------------ occlusion_check: expected_blob (release switch, off by default)
def _blob(xyz_top, area):
    return Detection((0.0, 0.0), np.asarray(xyz_top, float), 0.0, area, np.zeros((1, 1), bool))


def _expected(area: float):
    return ObjectStateEstimator(SIZE, 10, 0.8, occlusion_check="expected_blob", expected_area=lambda det: area)


def test_largest_blob_locks_out_a_flat_cube_after_it_was_tipped_on_an_edge():
    """The published yardstick, as measured in instruction #139 (cube seed 40003): a tipped cube's 536 px blob
    becomes the reference, and the same cube lying flat in full view (354 px) is never trusted again."""
    est = _estimator()
    ee = np.array([0.3, 0.08, 0.13])
    est.update(_blob([0.47, 0.11, 0.05], 536), ee, 0.08, False)        # tipped: its sides in view
    est.update(_blob([0.41, -0.01, SIZE], 354), ee, 0.08, False)       # flat, fully visible
    assert est.frames_since_detection == 1


def test_expected_blob_trusts_the_same_flat_cube_whatever_was_seen_before():
    est = _expected(356.0)
    ee = np.array([0.3, 0.08, 0.13])
    est.update(_blob([0.47, 0.11, 0.05], 536), ee, 0.08, False)
    pos = est.update(_blob([0.41, -0.01, SIZE], 354), ee, 0.08, False)
    assert est.frames_since_detection == 0
    np.testing.assert_allclose(pos, [0.41, -0.01, SIZE / 2])


def test_expected_blob_rejects_a_partly_hidden_cube_and_trusts_a_tilted_one():
    """Instruction #166 (cube seed 60002): a hand over one edge left 274 of about 375 px (73%) - rejected, as
    the published check does; later the cube rested tilted, a 462 px blob - trusted."""
    est = _expected(375.0)
    ee = np.array([0.5, 0.0, 0.12])
    est.update(_blob([0.513, -0.153, SIZE], 375), ee, 0.08, False)
    pos = est.update(_blob([0.509, -0.150, SIZE], 274), ee, 0.08, False)
    np.testing.assert_allclose(pos, [0.513, -0.153, SIZE / 2])
    assert est.frames_since_detection == 1
    est.update(_blob([0.47, 0.107, 0.05], 462), ee, 0.08, False)
    assert est.frames_since_detection == 0


def test_expected_blob_needs_the_geometry_and_a_known_check():
    with pytest.raises(ValueError):
        ObjectStateEstimator(SIZE, 10, 0.8, occlusion_check="expected_blob")
    with pytest.raises(ValueError):
        ObjectStateEstimator(SIZE, 10, 0.8, occlusion_check="top_face")


def test_the_expected_blob_matches_what_the_real_camera_sees_of_a_whole_cube(cfg, scene):
    """The yardstick is the camera's own geometry: anywhere on the floor, at any yaw, a whole cube's blob is
    within a few percent of it, far from the 80% line."""
    from pickplace.perception import projected_cube_area
    cam = RGBDCamera(cfg.camera, scene.client)
    det = ColorObjectDetector(cfg.perception)
    rng = np.random.default_rng(7)
    ratios = []
    for _ in range(20):
        scene.randomize_object(rng)
        scene.step(30)
        f = cam.capture()
        d = det.detect(f.rgb, f.depth, cam.intrinsics, cam.T_world_cam)
        assert d is not None
        centre = d.position - [0.0, 0.0, cfg.object.size / 2]
        ratios.append(d.area_px / projected_cube_area(centre, cfg.object.size, d.yaw, cam.intrinsics, cam.T_world_cam))
    assert min(ratios) >= 0.95 and max(ratios) <= 1.05, np.round(ratios, 3)
