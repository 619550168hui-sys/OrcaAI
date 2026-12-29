# 部署与连接

先读项目约定。若 `dev/AGENTS.md` 要求的知识库路径配置缺失，记录该缺口并在实现分析前取得有效路径。项目路径由用户或当前 RE 工作区确定，默认 `D:\RE\dev`。本技能脚本从其自身目录解析资源，可从解压位置运行。

## 预检与补齐

1. 优先读 Unity MCP 的 `mcpforunity://instances`。多实例时选择精确 ID 并读取 `mcpforunity://project/info` 核对绝对路径，再读 `mcpforunity://editor/state`。只按工程名匹配不够。检查可用工具时读 `mcpforunity://custom-tools`。
2. 从技能目录运行 `pwsh -NoProfile -File scripts/Setup-ReQa.ps1 -ProjectRoot 'D:\RE\dev'`。这是只读预检。运行 `-Repair` 时从包内补缺失的 `unity-functional-test-cases`。如已装版本完整则保留。若文件缺失而已有文件和包内版本冲突，先核对本地修改，再按批准的版本补齐。
3. MCP 未连接时按预检状态处理。已有声明但 PackageCache 未解析时，让 Unity Package Manager 完成解析并检查 Console。编辑器包完全缺失时使用 `-Repair -InstallUnityPackage`，将随包提供的 MCP for Unity 10.3.0 安装为嵌入包。仅在当前环境安装授权覆盖 `Packages/com.coplaydev.unity-mcp` 时使用此项。Unity 自己解析其依赖并可能更新锁文件。保留已有可用版本；项目规则若明确禁止写入 Packages，先报告所需权限。
4. 本地服务器缺失时使用 `-Repair -StartServer`。脚本使用包内锁定源码，在用户本地应用数据目录建立独立环境，只监听 `127.0.0.1:8080`。已有监听时先通过 MCP 验明服务，端口冲突时排查占用，不停止别的程序。缺 uv 时调用 WinGet 安装 Astral 的 uv，服务器的 Python 和锁定依赖首次安装需要下载，依赖安装会校验锁文件哈希。已有 Unity 和许可证是运行 RE 的前置条件。若编辑器尚未打开，通过 Unity Hub 打开项目指定版本，避免启动重复实例。
5. 需要注册到 Codex 时运行 `-Repair -RegisterCodex`。脚本只添加缺失的 `unityMCP`，保留其他配置。注册后按客户端需要重开 Codex 或开启新会话。已有配置指向别处时先核对其用途。因连接器登记需要重载而受阻时，执行到可核对状态后说明恢复入口。
6. 若本地服务就绪但未见 RE 实例，使用 Unity 的 `Window > MCP for Unity` 面板，选择本地 HTTP 并在目标编辑器执行 Connect。优先用可用界面工具完成，不能操作时指出缺少的界面权限或会话状态。无需读取或改写现有凭据。再次读取实例、工程路径、编辑器状态后才能继续。

MCP 官方操作参考随包保存在 `assets/upstream/unity-mcp-skill/`。遵守本项目的只读和执行范围。重试应由可观察的变化触发，例如安装完成、编译完成或编辑器连上服务器。端口冲突、许可证、权限、网络、客户端重载等无法自愈时，报告已完成步骤和唯一必要的后续操作。

手工用例导出和结果回填使用 Codex 提供的 Spreadsheets 能力及 `load_workspace_dependencies`。它提供 Python、Node.js 和 Artifact Tool。需要时加载宿主能力，项目内 `node_modules` 不作替代。该宿主能力、Unity 编辑器授权及测试账号由运行环境提供。
