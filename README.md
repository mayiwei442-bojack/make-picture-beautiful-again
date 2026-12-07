# Make Picture Beautiful Again

以个人照片为内容，通过五种独立艺术方法重新表达照片里的主体、光色和空间关系。用户明确选择一种 Skill，任务全程使用该 Skill。

| Skill | 作品布局 |
| --- | --- |
| Poetic Frame · 诗意留影 | 全尺寸原图 + 诗意抽象 |
| Spatial Echo · 空间回响 | 全尺寸原图 + 空间关系重构 |
| Reality Glitch · 现实错位 | 3:4 单幅艺术重构 |
| Memory Spectrum · 记忆光谱 | 感官印象、照片、关系残留三联 |
| Visual Odyssey · 视觉漫游 | 照片、感受、解构、重生四联 |

当前处于 P1。五个 Skill 都有显式入口和逐联 Prompt 编译。项目 CLI 负责锁定和校验源图、导入观察与候选、编译请求及合成预览。Codex 用各联请求调用内置 imagegen，并检查返回的图像。

Windows PowerShell、macOS 和 Linux 运行以下命令需要 Python 3.11 或更新版本及 uv。

```sh
uv sync --locked
uv run --locked pytest
uv run --locked python scripts/mpba_cli.py --help
uv run --locked python scripts/mpba_cli.py check-installation --skill poetic-frame
uv run --locked python scripts/build_skills.py
```

将本地照片的路径传给 `init`，再用返回的任务 ID 验证锁定文件。路径有空格时用引号。

```sh
uv run --locked python scripts/mpba_cli.py init --skill poetic-frame --source "photo.jpg"
uv run --locked python scripts/mpba_cli.py verify-source --job JOB_ID
```

后续本地步骤可使用 `import-analysis --job JOB_ID --file analysis.json`、`plan --job JOB_ID --candidates candidates.json --seed 0` 和 `compose --job JOB_ID --panel abstraction=panel.png`。这些命令与上面示例使用同一 Python 启动方式。分析和候选文件由实际观察者提供，字段定义在 `shared/mpba/schema.py`。三联、四联在实际裁剪时需记录批准及受保护主体范围。CLI 的候选图保存在忽略目录 `work/jobs/`。

计划确定后，按需要生成的面板分别编译。例如：

```sh
uv run --locked python scripts/mpba_cli.py compile-host --job JOB_ID --panel abstraction
```

| Skill 入口 | 可编译的艺术联 | 默认目标画幅 |
| --- | --- | --- |
| [poetic-frame](skills/poetic-frame/SKILL.md) | `abstraction` | 原图宽度 × 原图高度 |
| [spatial-echo](skills/spatial-echo/SKILL.md) | `structure` | 原图宽度 × 约 1.25 倍原图高度 |
| [reality-glitch](skills/reality-glitch/SKILL.md) | `collage` | 1536 × 2048 |
| [memory-spectrum](skills/memory-spectrum/SKILL.md) | `sensation`、`residue` | 每联 1920 × 1080 |
| [visual-odyssey](skills/visual-odyssey/SKILL.md) | `emotion`、`structure`、`rebirth` | 每联 1600 × 800 |

编译结果写入 `work/jobs/JOB_ID/prompts/<panel>-<attempt>.json`，包含版本、源图与可选风格图角色、目标尺寸、Prompt 和哈希。用 `--style-reference PATH` 显式传入所选的参考文件。以上为编译目标，生图后仍须核对实际画幅。原图联由合成引擎从任务锁定的原照读取。

## 独立安装与调用

`build_skills.py` 默认生成五个独立 Codex 安装包与安装器。每包有一个 Skill 入口、模板、参考索引、引擎和依赖锁。对本地生成的可信 ZIP，下面的命令可在 Windows、macOS 和 Linux 安装一个选定的 Skill：

```sh
uv run --locked python scripts/build_skills.py --output dist/codex
python dist/codex/install_skill.py dist/codex/poetic-frame-0.1.0-codex.zip
```

安装器默认写入用户的 `~/.agents/skills`，也接受 `--skills-dir PATH`。如果多次安装同一份包，安装器验证已有文件即可。已有不同版本的目录时，先选另一安装目录。若 Codex 列表未刷新，重开 Codex。首次执行需要本机的 `uv` 和 Python 3.11 或更新版本，`uv` 按包内锁定版本准备依赖。[Codex 本地 Skill 目录](https://learn.chatgpt.com/docs/build-skills#where-codex-loads-local-skills)

安装后上传照片，显式点名即可，例如「用 `$poetic-frame` 处理这张照片」。Codex 执行 [宿主流程](docs/skill-host-workflow.md) 的锁图、观察、`prepare-host`、内置 imagegen、`stage-host` 和复核。通过主体与艺术审核的候选可用 `publish-host` 写出 `final.png`。固定画幅无法兼容或保护性裁剪待确认时，流程会报告具体条件。独立包内有相同的宿主流程说明，调用时无需本仓库。原参考图片仍由本地素材库管理，可手动指定给兼容的任务。

在解压得到的单个 Skill 目录内可运行 `uv run --locked --no-dev python mpba_cli.py check-installation`。已安装的目录也能进行同一检查。历史 P0 测试包可用 `build_skills.py --p0` 构建。

规范、架构、真实进度、测试与参考作品见 [Spec v1.1](docs/SPEC.md)、[架构](docs/architecture.md)、[开发计划](docs/development-plan.md)、[测试计划](docs/testing-standard.md)、[参考研究](docs/reference-study-overview.md) 和 [模型能力](docs/model-capabilities.md)。
