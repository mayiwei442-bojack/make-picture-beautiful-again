# Reality Glitch · 现实错位

P1 调试版 0.2.4。用户显式选择该 Skill 后，用真实照片的肤色、衣饰和重要物体色相构建保留清单。沿来源边界铺两到三个哑光大色形，用有边界的色阶保留细节，再将一个可追溯的元素绘成平面巨物，放入开阔区域。少量同源小元素沿弧线延续巨物的动势。

查看 [Skill 入口](SKILL.md)、[三组参考观察](references/reference-study.md) 和 [真实调试记录](references/color-regression.md)。开发环境先锁图、导入分析并确认候选，再运行 `uv run --locked python scripts/mpba_cli.py compile-host --job JOB --panel collage`。把输出里的 Prompt 和有序来源图传给 Codex 内置编辑工具。

用户补充的三组对照图位于 [视觉素材](assets/references/user-supplied/)，正例、去色反例及对应照片在 [素材索引](references/reference-index.json) 中标明。
