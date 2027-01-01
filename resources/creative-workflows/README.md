# Creative workflows and prompt skills

Reference material collected from the supplied JSON workflows and ZIP archive. The files are preserved for later reuse; they are not wired into WiseAI Studio yet.

## Contents

- `character sheet.json` — ComfyUI workflow for a character-sheet image. It uses SD3/AuraFlow model, text conditioning, sampler, VAE decode, and image save nodes.
- `Tạo hàng loạt ảnh từ prompt.json` — ComfyUI workflow for loading prompts and generating image batches. It includes Inspire nodes (`LoadPromptsFromFile`, `UnzipPrompt`) and other custom nodes, so it needs the corresponding ComfyUI extensions and models.
- `ghibli-short/SKILL.md` — prompt-writing skill for short animated-film concepts, character continuity, scene planning, and visual direction.

## Compatibility

The two JSON files are ComfyUI graph exports, not WiseAI Studio workflow exports. They cannot be imported into WiseAI Studio's Workflow Editor as-is. Keep the original files intact when adapting them; first verify node extensions, model checkpoints, LoRAs, and input file paths in the target ComfyUI installation.

## Suggested use

1. Read `ghibli-short/SKILL.md` when drafting a short-film prompt and storyboard.
2. Use `character sheet.json` as a reference for character consistency setup.
3. Use `Tạo hàng loạt ảnh từ prompt.json` as a reference for batch prompt generation.
4. Adapt and test in ComfyUI before considering a WiseAI integration.
