<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/mascot.png">
    <img src="art/source/mascot_anim.webp" width="210" alt="举着放大镜张望的薄荷色小侦探">
  </picture>
</p>

<h1 align="center">Codex Routing Detector</h1>

<p align="center">
  <b>你叫的是 <code>gpt-6.3-astra</code>……可真正回答你的，是谁呢？🔍</b><br>
  <sub>一个小小的 Windows 应用，小侦探和瞭望员帮你查出真相。</sub>
</p>

<p align="center">
  <a href="https://github.com/darkdarkcocoa/codex-routing-detector/releases/latest"><img alt="最新版本" src="https://img.shields.io/github/v/release/darkdarkcocoa/codex-routing-detector?style=flat-square&color=8b7bff&label=release"></a>
  <img alt="Windows" src="https://img.shields.io/badge/Windows-exe-5cc8ff?style=flat-square">
  <img alt="Python 3.8+" src="https://img.shields.io/badge/python-3.8%2B-3ee6a0?style=flat-square">
  <a href="LICENSE"><img alt="MIT 许可证" src="https://img.shields.io/badge/license-MIT-c46bff?style=flat-square"></a>
</p>

<p align="center">
  <a href="https://github.com/darkdarkcocoa/codex-routing-detector/releases/latest"><b>⬇️ 下载</b></a> ·
  <a href="https://darkdarkcocoa.github.io/codex-routing-detector/intro/?voice=zh&sub=zh">🎬 观看介绍</a> ·
  <a href="README.md">🇺🇸 English</a> ·
  <a href="README.ko.md">🇰🇷 한국어</a> ·
  <a href="#faq">💬 常见问题</a>
</p>

<p align="center">
  <a href="https://darkdarkcocoa.github.io/codex-routing-detector/intro/?voice=zh&sub=zh"><img src="docs/intro/preview.webp" width="800" alt="观看一分钟介绍：小侦探负责检查，瞭望员接手实时监控"></a><br>
  <sub>🎬 <b>一分钟介绍</b> · 点击图片，有声观看<br>🎙️ 配音 English、日本語、中文 · 💬 字幕 한국어、English、日本語、中文</sub>
</p>

## ✨ 它能做什么

Codex 总是*说*自己在用你选的模型。这个应用不听它说，而是直接去问**服务器**，再用一句话告诉你：你叫的是哪个模型，实际回答的又是哪个。

![检查完成后的 Codex Routing Detector 窗口](docs/screenshot.png)

| | | |
|:-:|---|---|
| <img src="docs/mood-ok.png" width="44"> | **All good**（一切正常）💚 | 回答你的就是你选的模型。 |
| <img src="docs/mood-rerouted.png" width="44"> | **Rerouted**（被调包）❤️‍🔥 | 回答你的是别的模型，例如 `gpt-6-astra → gpt-5.6-luna`。 |
| <img src="docs/mood-error.png" width="44"> | **Needs a look**（需要留意）💛 | 你的套餐里没有这个模型，或者服务器太忙。过一会儿再试试。 |

- 🔍 **检查**：点一下按钮，大约 30 秒，得到一个明确的答案。
- 🗺️ **子智能体地图**：每个子智能体背后到底是哪个模型，一眼就能看清。
- 🔭 **实时监控**：在你使用 Codex CLI 工作时，逐条盯住每个回复，不产生额外用量。
- 🔒 **数据留在你的电脑上**：不保存提示词和回答，唯一的对外访问是检查新版本。

> 🌏 应用界面目前只有英语和韩语。下文保留英文按钮名，并附上中文说明。

## 👭 认识一下她们

🔍 **薄荷色小侦探**负责检查。她举着放大镜东看看、西闻闻，最受不了偷偷调包。

<img src="docs/mascot-moods.png" alt="小侦探的四种表情：一切正常、被调包、需要留意、还没有结果">

🔭 **瞭望员**负责实时监控。她会一跃而入，和小侦探击个掌，然后接班：*“包在我身上！”*

<p align="center"><img src="docs/guard-change.webp" width="800" alt="瞭望员跳进来，两人聊了几句，击掌，然后交换位置"></p>
<img src="docs/lookout-moods.png" alt="瞭望员的五种表情：休息中、监视中、一切正常、发现调包、咦？">

## 📦 安装

- **Windows**：从 [Releases](https://github.com/darkdarkcocoa/codex-routing-detector/releases/latest) 下载
  `codex-routing-detector.exe`，双击即可运行。第一次打开时 SmartScreen 可能会拦一下（*更多信息 → 仍要运行*）。之后它会自动更新。
- **Python 3.8+**：
  ```
  pipx install git+https://github.com/darkdarkcocoa/codex-routing-detector
  pipx inject codex-routing-detector pywebview
  codex-routing-detector-gui
  ```

你只需要一个已用 ChatGPT 登录的 Codex（CLI 或桌面版）。实时监控需要 CLI。

## 🚀 怎么用

1. 打开应用。它会从 `~/.codex/config.toml` 读取你正在用的模型。
2. 点击 **Check**（检查），等大约半分钟。
3. 看卡片：你**叫的**模型（Called）旁边，就是**实际回答的**模型（Answered by）。🎉

在用子智能体？在 Check 标签页顶部选择 **Persistent + sub-agents**。它会让 Codex 以 Persistent 模式启动两个子智能体，并画出一张地图，标明每一个是由哪个模型回答的。用量是普通检查的几倍。

![子智能体检查：地图显示第二个子智能体被调包](docs/screenshot-agents.png)

想边工作边盯着？打开 **Live monitor**（实时监控），点击 **Start monitoring**（开始监控）。会弹出一个 Codex 窗口，每来一条回复就多一行记录。如果 Codex 启动了子智能体，**Agent** 一列会显示它们的名字，同样的地图会标出各自的模型。

![会话进行中的实时监控标签页](docs/screenshot-live.png)

> 💡 刚开始时出现的小模型记录（例如 `gpt-5.6-luna → gpt-5.6-luna`）只是 Codex 在给对话起标题。只有*你的模型 → 另一个模型*才算被调包。

## 💭 为什么做这个

2026 年 9 月，`gpt-6-astra` 突然感觉变弱了。请求里写的是 `gpt-6-astra`，服务器自己的回复里却写着 `gpt-5.6-luna`，而 Codex 里没有任何提示。😿 Codex 的窗口和日志只显示你*请求的*模型，所以这个应用去读服务器所说的、实际运行的那一个。

<a name="faq"></a>

## 💬 常见问题

<details>
<summary><b>用它会不会导致账号被标记？</b></summary>

它做的事和平时使用 Codex 没有区别。检查时，它用你自己的 Codex CLI 发送一句 `Reply with exactly the single word: pong`，在服务器看来和你亲手输入一样。实时监控本身不发送任何请求，只是按照 Codex 为公司代理正式支持的方式（[`CODEX_CA_CERTIFICATE`](https://developers.openai.com/codex/auth)）逐字节转发 Codex 的流量。没有人能保证零风险，所以请不要不停地循环检查。
</details>

<details>
<summary><b>检查一次要多少用量？</b></summary>

一到两个小请求（一轮对话；Codex 0.179 之前的版本还有一次预热），每个大约 1.2 万到 1.9 万输入 token 的系统提示词，加上几个输出 token。它和其他 Codex 对话一样计入用量。实时监控不增加用量。
</details>

<details>
<summary><b>它会保存什么？会联网吗？</b></summary>

检查会把服务器的原始消息保存在一个私有的临时文件夹里（点 **Log folder** 打开）；你的请求、认证头和 Cookie 从不保存。实时监控只在内存里保留模型名、智能体名、ID、状态和时间。启动时，应用会向 `api.github.com` 询问一次有没有新版本，exe 会在核对文件的 SHA-256 之后自动更新（可用 `--no-update-check` 关闭）。字体和图片都已内置。
</details>

<details>
<summary><b>我看到了 “Rerouted”，应该反馈什么？</b></summary>

点击 **Copy report**（复制报告）：里面包含回复 ID、时间（UTC）、请求的模型和实际回答的模型、你的套餐和用量，以及 Codex 版本。📮
</details>

<details>
<summary><b>为什么 <code>openai/gpt-6-astra</code> 会变成 <code>gpt-6-astra</code>？</b></summary>

Codex 的模型名没有供应商前缀，服务器也会拒绝带前缀的名字。所以应用会检查去掉前缀的名字，并在 **Details**（详情）里说明。
</details>

## 🧰 想了解更多

窗口选项、命令行参数、全部判定结果、工作原理和手动检查的方法，请看[英文 README](README.md#-for-the-curious)。

## 💜 致谢

- 小侦探和瞭望员由 NovelAI Diffusion V5 绘制，换班动画由 MiniMax H3 制作；详见 [`art/`](art/README.md)。
- 字体：NanumSquareRound、JetBrains Mono 和 Fredoka，均采用 SIL Open Font License 1.1（[声明](docs/FONT-LICENSES.txt)）。
- 构建、测试和设计说明：[`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md)。
- [MIT 许可证](LICENSE)。

<p align="center"><sub>愿你的模型，永远名副其实。🔍✨</sub></p>
