# blender-test — headless Blender on GitHub Actions

A pure Blender (no Remotion/Three.js/Kokoro/captions) proof-of-skill:
`blender/scene.py` builds the whole scene procedurally (torus-knot hero,
3 orbiting emissive spheres, 120-star field, camera dolly) and the
`blender-render` workflow renders it headlessly on free GitHub runners.

## Render

```bash
# quick look: single frame 60
gh workflow run render.yml -f start_frame=60 -f res_x=270 -f res_y=480 -f samples=16

# full 300-frame test (10s @ 30fps, vertical 540x960, 2 parallel runners)
gh workflow run render.yml -f frames=300 -f chunks=2 -f samples=32

# download result
gh run download <run_id> -n final-video -D out/
```

Blender 4.2.1 is downloaded and cached per-runner (`actions/cache`), since
GitHub runners don't ship Blender. Frames render as PNGs per chunk and are
stitched with ffmpeg (`libx264`, crf 18). No audio track is produced.

## Scene

Edit `blender/scene.py` — materials, orbit radii/speeds, camera path and
render settings (resolution/samples/engine) all live there. The script
accepts `--frames START END`, `--frame N`, `--res-x/--res-y`, `--samples`
and `--engine CYCLES|BLENDER_EEVEE_NEXT`.
