# In Falsus 拼豆工坊

我第一次通关的时候基本没碰拼豆，后来想补全成就，才发现光是弄明白先拼哪张卡就挺费劲。自己打的时候，我都是探索和精通穿插着做，干脆把这套流程写成了工具。

**[下载 Windows 版](https://github.com/T-friston/InFalsus-AutoCraft/releases/latest/download/InFalsus-AutoCraft-Windows-x64.zip)**　·　[更新记录](https://github.com/T-friston/InFalsus-AutoCraft/releases)　·　[详细用法](docs/guide.md)　·　[反馈问题](https://github.com/T-friston/InFalsus-AutoCraft/issues)

Windows 10 / 11 x64，实测 Windows 11。把 ZIP **全部解压**到任意文件夹，双击 `InFalsus-AutoCraft.exe`。不用装 Python，也不用放进游戏目录。

## 我只想把精通做完

1. 游戏切成简体中文，用窗口或无边框模式。建议先用 1920 × 1080。
2. 进一次制卡界面，把粒子栏调成「全部」「色彩升序」，再回到「配方」列表，清掉筛选。
3. 在助手的「自动脚本」里选「一条龙 · 自动探索和精通」，点「开始任务」。不用逐张勾选。确认后 60 秒内切回游戏。

缺格子就先探索，够拼了就制卡。只想拿精通奖励，可以取消「精通完成后补齐剩余探索」，省点豆子。

**开跑前先备份存档，留好豆子和卡位。** 助手会操作鼠标，实际消耗豆子，默认优先用低效能的。想停就切出游戏或按住 Esc。下次从配方列表重开，已经完成的会跳过。

![一条龙的选项和开始任务按钮在左下角](docs/preview.png)

## 我想自己拼，就想知道下一张做什么

打开助手，切回游戏。小窗会根据你已经开的技能、探索进度和库存推荐下一项。进棋盘先看目标，卡住了再点「提示一颗」。点「自己拼」就能收起提示。

| 先拼哪张 | 这张要什么 | 下一颗放哪 |
| --- | --- | --- |
| ![推荐精通](docs/suggest.png) | ![挑战目标](docs/goal.png) | ![单步提示](docs/hint.png) |

- **先试拼**　工坊里随便摆、撤销、存方案，不花游戏里的豆子。
- **查库存**　小窗能看还缺哪些豆子、去哪刷。清理需单独确认，确认后会真的删除。
- **打歌前**　进「装备配置」看胜负估算和 BREAK 余量。特殊效果和漏键时机都会影响结果。

我在测试档上分批跑完了 **85 项精通和 42 张配方的探索**。调试中途停过几次，从零到满进度的一次连续运行还没实机测完。遇到问题，麻烦带上卡名、分辨率、最后几行日志和截图，别上传个人存档。

## 友情链接

[InFalsusPerfPatch · In Falsus 性能修复](https://github.com/nanagokyuu/InFalsusPerfPatch)　移动鼠标掉帧、打 BOSS 卡顿的话，可以看看这个项目。拼豆工坊可以独立使用。

非官方工具。原创代码采用 [MIT 许可](LICENSE)。[从源码运行和打包](docs/guide.md#从源码运行)　·　[第三方组件](docs/third-party.md)
