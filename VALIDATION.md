# Public package validation

- 48 buildings retained.
- Synthetic building curves recomputed independently from a fixed formula; aggregate reconciled.
- Private meter fields, known private aggregate values, local paths and common secret formats absent from published text and GLB JSON.
- GLB parsed; all extras removed before export.
- Two generated MP4s decode successfully, run 60 seconds and contain no original audio.
- Remotion local imports and all static asset references resolve.
- Original private recordings, metadata, loads and mixed audio excluded.

Browser rendering and GLB export were checked locally. A full Remotion dependency install, bundle and timeline render were not run in this environment. The supplied MP4s are independently rendered public model previews, not exports of the Remotion timelines.
