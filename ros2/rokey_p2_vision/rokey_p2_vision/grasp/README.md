# Grasp geometry (Track B)

`propose_grasps` in [`geometry.py`](geometry.py) is the only public entry.
It returns camera-frame hypotheses or `[]`. It does not pick detections,
check stamps, or talk to ROS.

## What it does now

1. ROI depth → 5 mm voxels → top-down occupancy (holes filled).
2. Zhang-Suen skeleton ([`skeleton.py`](skeleton.py)).
3. Classify ([`asymmetric.py`](asymmetric.py)):
   - junction → `asymm-fork` (hammer T, pliers Y)
   - thick-thin bar → `asymm-dt`
   - otherwise `symmetric` (bolt, double-ended wrench)
4. Asymmetric: station is **40 mm** in from the free end of the chosen handle
   (`HANDLE_INSET_M`). Shorter handles clamp before the head.
5. Antipodal 180° chord through that cell ([`antipodal.py`](antipodal.py)).
6. Rank and convert to `GraspHypothesis` (quaternion, `width_m`, `quality`).
   `xyz` is the visible lid walked **into the object** along the outward
   surface normal by half the finger-tip length (`GRASP_INSERT_M` = `h/2`).
   The node does not seat on the table plane after this — that would
   double-drop. Camera `+Z` is into the scene, so a top face's outward
   normal has `n_z < 0` and the insert *increases* `z`.

The ROS `strategy` string `geometry-1d-pca-rg2` is the v1 contract name in
`GetGraspCandidates.srv`. It does not describe PCA any more.

Team-facing walkthrough: [`docs/study/grasp-algorithm.md`](../../../../docs/study/grasp-algorithm.md).
