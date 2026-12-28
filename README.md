# 抖音直播 · 认证主播采集

按关键词搜索抖音直播间，拿到主播的 `uid` / `sec_uid` / `昵称`，只保留蓝V（企业认证）的主播。

## 启动

双击 **启动.bat**（或 `run.py`）。

**第一次打开会先出现激活窗口**：复制里面的机器码发给作者，拿到激活码粘贴进来，
激活成功后才进主界面。详见下面的「授权与激活」。

右上角「配色」可以切换背景色（雾灰 / 米杏 / 雾蓝 / 灰绿 / 淡紫），会记住选择。

首次在新机器运行：

```powershell
python -m pip install -r requirements.txt
```

## 界面说明

**CK 池**
- `导入 CK`：支持 `.txt` / `.csv` / `.xlsx`，一行一个完整 Cookie。
- `添加 CK`：直接粘贴，一行一个。
- 导入后自动解析成 昵称 / uid / sec_uid。
- 采集时从上到下逐个使用，遇到验证码、请求频繁、失效会自动切换下一个。
- 表格可上下、左右滚动，长 sec_uid 不会看不到。
- 右键：多选删除、更新当前状态、打开自动化。
- 双击某一行：打开内嵌浏览器（自动化窗口），用这个 CK 登录抖音，手动过滑块/验证码；窗口不用关，双击另一行会直接把新 CK 换进去。
- 正在使用的 CK 和正在搜索的关键词，整行会高亮。

**关键词**
- `导入关键词`：支持 `.txt` / `.csv` / `.xlsx`（取第一列，自动跳过表头）。
- `添加关键词`：一行一个，也支持逗号分隔。
- `起始` 下拉框：选择从第几个关键词开始，只搜它和它下面的，上面的跳过。
- 搜完的关键词标 `已搜索`，下次自动跳过；被限流没搜完的标 `未完成`，下次会重试。
- 中断（手动停止、限流、关掉程序）会记住停在第几页：关键词显示 `未完成·第6页`，下次从那一页继续，不会从第 1 页重来，已采过的主播也不会重复写入。
- 点「起始：…」按钮会弹出全部关键词，选中即从它开始；直接点下面表格某一行也能切换起始位置。
- 最右边「请求间隔 [1.0] s」：手动输入每页 / 每个关键词之间停多少秒，一位小数，0 表示不停。
- 右键可多选删除。

**日志**
- 底部实时输出当前关键词、第几页、每页多少主播、累计多少认证。
- 底部右侧显示「授权：剩余 N 天」，到期会自动停止采集；右上角「授权」可查看机器码、
  授权状态，或粘贴新激活码续期。

## 输出

- `out/certified.jsonl`：每行一个蓝V主播（JSON）。
- CSV：默认 `out/certified.csv`，可在日志栏右上角「CSV 路径」直接改，或点「选择路径」另存；字段为 `keyword, nickname, sec_uid, uid, cert_label, room_id`。
- `out/profiles.json`：sec_uid → 认证字段缓存，避免重复请求。
- `data/state.json`：CK、关键词状态、每个关键词爬到的页码与已采 sec_uid，关掉程序也不丢。

JSON 字段：

```json
{"keyword":"律师","uid":"99796875184","sec_uid":"MS4wLjABAAAA...",
 "nickname":"丁汝兰律师","room_id":7709885492845710099,
 "cert_label":"职业认证(黄V):律师",
 "verification_type":0,"custom_verify":"",
 "enterprise_verify_reason":"",
 "account_cert_info":"{\"label_style\":3,\"label_text\":\"律师\"}"}
```

## 认证判定

只保留蓝V：直播搜索卡片里 `enterprise_verify_reason` 非空（如「旗舰店账号」「XX公司」）才收，黄V、职业认证、普通账号全部丢弃。

因为只看卡片字段，不再对每个主播额外查一次用户主页，速度快很多。

## 限流

搜索接口被限流时不会报错，而是返回空数据。程序检测到第一页为空会自动判定「疑似限流」，换下一个 CK 重试同一页；所有 CK 都不可用会停止，当前关键词保留为「未完成」。建议 CK 多一些、间隔别调太小。

每次点「开始爬取」，所有 CK 都会重新请求一次验证，不会直接沿用上次的「失效/验证码」状态；通过就改回「正常」继续跑，仍然失败才跳过。

## 授权与激活（商用）

纯离线：没有服务器，客户端只做验签、机器绑定和到期判断。
私钥只在你手里，客户拿到的 exe 里只有公钥，所以别人无法自己造激活码。

### 一、机器码

机器码由 `MachineGuid` + 主板 UUID 哈希而成，与下面这条 PowerShell 完全等价：

```powershell
$g=(Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Cryptography').MachineGuid
$u=(Get-CimInstance Win32_ComputerSystemProduct).UUID
$s=("DS|V1|$g|$u").ToUpperInvariant()
$h=[System.Security.Cryptography.SHA256]::Create().ComputeHash([System.Text.Encoding]::UTF8.GetBytes($s))
-join ($h[0..15] | ForEach-Object { $_.ToString('X2') })
```

三种取法，结果一致：

- 客户打开软件，激活窗口直接显示，点「复制机器码」就能发给你；
- `抖音直播采集.exe --machine-code` 在命令行打印（只有 ASCII，控制台不会乱码）；
- `抖音直播采集.exe --license-status` 查看授权状态，中文详情写进 `data/license_status.txt`；
- 上面那条 PowerShell。

重装系统、换主板/硬盘、虚拟机克隆都可能改变机器码，这时需要重新发码。

### 二、发码器（中控）

双击 **发码器.bat**（等价于 `.venv\Scripts\pythonw.exe keygen\main.py`），只有你能用：

1. 粘贴客户发来的机器码（会自动校验格式）；
2. 选时长：1/3/7/15/30/90/180/365 天、自定义天数、指定到期日、永久；
3. 需要的话填备注（订单号、客户昵称）；
4. 点「生成激活码」，弹窗里点「复制激活码」发给客户。

签发记录在 `keygen/data/ledger.json`，界面上能看到每张码的机器码、到期时间、剩余天数。
给同一台机器再发码就是续费；界面会提示它已经有未过期授权。
「校验激活码」可以核对客户手里那张码是否有效、是否配错机器。

到期时间按**签发时刻**算（不是首次激活时刻），因为离线环境下客户端时间不可信。

### 三、客户激活

1. 客户第一次打开软件 → 只出现激活窗口，主界面不会创建；
2. 客户复制机器码发给你；
3. 你把激活码发回去，客户粘贴 → 点「激活」；
4. 之后正常使用，主界面底部显示「授权：剩余 N 天」，右上角「授权」可查看信息或换新码。

激活码约 177 个字符（含 `DS1-` 前缀和分隔符），只能复制粘贴，不适合手敲。
一个激活码只认一台机器：复制到别的电脑会因为机器码对不上而拒绝。

### 四、到期与时钟

- 到期后启动直接被挡在激活窗口，运行中的会自动停止采集并提示；
- 本地记了见过的最晚时间 `last_seen`，之后按 max(当前时间, last_seen) 判断，
  所以「用到到期再把时钟调回去」没用；
- 时钟比记录早 24 小时以上会提示「系统时间被调早了」。

离线方案绕不过去的部分：重装系统、删掉 `data/license.json`、或者直接改程序，
都能清零或绕过这些记录。想更严只能上服务器校验或加密狗。

### 五、密钥

| 文件 | 作用 | 能否泄露 |
|---|---|---|
| `licensing/public_key.py` | 客户端内置公钥 | 可以，跟着 exe 发布 |
| `keygen/keys/ed25519_private.hex` | 签发私钥 | **绝对不能** |

- 私钥丢了就再也签不出客户端认的激活码，请离线备份（U 盘 / 密码管理器）；
- 私钥泄露 = 任何人都能自己发码，需要马上轮换；
- 轮换：`python tools/gen_keys.py --force`，公钥会写进 `licensing/public_key.py`，
  然后重新打包客户端。**已有的激活码会全部失效**，只能给老客户重新发。
- 不要把 `keygen/` 目录（含私钥和台账）发给客户或代理商。

### 六、自测

```powershell
.venv\Scripts\python.exe tools\test_license.py
```

覆盖签发/激活往返、一码一机、篡改、过期、永久授权、时钟回拨、台账去重，共 21 项。

### 七、已知限制

- PyInstaller 打包的 Python 程序能被解包，授权校验只是提高门槛，挡不住专门破解；
- 激活码较长，必须复制粘贴；
- 一台机器一张码，客户换机器/重装系统要重新发码，属于纯离线方案的固有成本；
- 没有在线撤销：码发出去、客户不联网也能用到到期。

## 代码结构

```
run.py            启动入口
app/main.py       QApplication
app/ui.py         主界面
app/engine.py     采集线程、CK 轮换、限流切换
app/browser.py    内嵌浏览器（手动过验证码）
app/store.py      本地状态与表格导入
app/activation.py 激活窗口（机器码 / 粘贴激活码 / 授权状态）
licensing/        离线授权：机器码、激活码编解码、Ed25519 验签、到期判断
keygen/           发码器（只在自己的机器上跑，含私钥）
tools/            密钥生成、授权自测
dy/client.py      直播搜索 / 用户主页 / 当前账号
dy/abogus.py      a_bogus 签名（纯 Python）
dy/fingerprint.py 指纹（按 cookie 里的屏幕/硬件对齐）
dy/sm3.py         SM3
```

## 注意

- 必须使用已登录的抖音 cookie，游客搜索会返回 2483。
- 抓取抖音数据违反其用户协议，请控制频率、自行承担风险，不要用于转售。
- `dy/abogus.py` 参考自开源项目 cv-cat/DouYin_Spider（该项目无 License），仅供自用。

## 自动化浏览器（DrissionPage）

- 双击 CK 行会打开独立浏览器窗口手动过验证码，无控制条，只显示浏览器。
- 用 **DrissionPage** 直接驱动本机 **Google Chrome** 的真实窗口（不使用
  Playwright/QtWebEngine，不注入 webdriver），尽量还原真实浏览器环境。
- 同一会话内切换 CK 只清除并重新注入 cookie，不会反复弹新窗口。
- 浏览器核心不打包进 exe，使用本机 Chrome。
- 可在 `config.json` 里指定：

  | 字段 | 说明 |
  |---|---|
  | `browser_executable` | 浏览器可执行文件绝对路径；留空自动探测 |
  | `browser_url` | 打开地址，默认 `https://www.douyin.com/` |
  | `browser_headless` | 无头模式（过滑块请保持 false） |

- 打包时不要用 `--add-binary` 把浏览器塞进去，体积会暴增几 GB；
  用自动探测即可在任何装了 Chrome 的电脑上直接跑。

## 打包 exe

已生成的成品在 `dist/`：

| 版本 | 路径 | 大小 | 启动 |
|---|---|---|---|
| 单文件版 | `dist/单文件版/抖音直播采集.exe` | 215 MB | 约 10–15 秒（解压） |
| 文件夹版 | `dist/文件夹版/抖音直播采集/抖音直播采集.exe` | 429 MB | 约 2 秒，更稳 |

两种版本都把 `data/`、`out/` 建在 exe 旁边。

重新打包：

```powershell
.venv\Scripts\pyinstaller.exe --noconfirm --clean --onefile --windowed ^
  --name "抖音直播采集" --icon "app.ico" ^
  --hidden-import DrissionPage --collect-data DrissionPage ^
  --hidden-import app.browser --hidden-import app.engine ^
  --hidden-import app.store --hidden-import app.ui ^
  --hidden-import app.activation --hidden-import licensing ^
  --hidden-import licensing.core --hidden-import licensing.crypto ^
  --collect-all cryptography ^
  run.py
```

去掉 `--onefile` 就是文件夹版。打包后可用 `抖音直播采集.exe --selftest` 自检，
结果写在 exe 旁边的 `data/selftest.log`。

打包给客户的版本里**不要**包含 `keygen/`、`keygen/keys/`、`tools/gen_keys.py`，
私钥一旦跟着 exe 发出去，整套授权就废了。客户端只依赖 `licensing/`（公钥 + 校验逻辑）。
