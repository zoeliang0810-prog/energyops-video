# EnergyOps Remotion — privacy-safe public edition

The latest two editable timelines are preserved: EnergyOps (Composition.tsx) and EnergyOps-Cinematic (Cinematic.tsx). Original recordings may contain real campus measurements, so they are deliberately NOT included. All video assets in this edition are newly rendered from the synthetic public 3D scene. The original mixed narration/music is replaced with silence. This changes the preview footage and soundtrack, not the segment timings or editable structure.

`npm ci` then `npm run dev` opens the compositions. Render: `npx remotion render src/index.ts EnergyOps out/energyops-public.mp4`. Internet access is required to install dependencies and, when needed, the browser.

Public MP4 previews are in ../videos/. They are labelled synthetic public previews; they are not copies of the private original films. Campus imagery is a generated model, not real-world video.
