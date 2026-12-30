# uiautomator2

[![PyPI](https://img.shields.io/pypi/v/uiautomator2.svg)](https://pypi.python.org/pypi/uiautomator2)
![PyPI](https://img.shields.io/pypi/pyversions/uiautomator2.svg)
[![codecov](https://codecov.io/gh/openatx/uiautomator2/graph/badge.svg?token=d0ZLkqorBu)](https://codecov.io/gh/openatx/uiautomator2)

[📖 Read the English version](README.md)

一个简单、好用、稳定的Android自动化的库

## 工作原理
本框架主要包含两个部分:

1. 手机端: 运行一个基于UiAutomator的HTTP服务，提供Android自动化的各种接口
2. Python客户端: 通过HTTP协议与手机端通信，调用UiAutomator的各种功能

简单来说就是把Android自动化的能力通过HTTP接口的方式暴露给Python使用。这种设计使得Python端的代码编写更加简单直观。

> 手机端的 APK 同样开源，源码已经并入本仓库的 [`server/`](server/) 目录（历史提交仍保留在已归档的 <https://github.com/openatx/android-uiautomator-server-jar>）。

> 还在用2.x.x版本的用户，可以先看一下[2to3](docs/2to3.md) 再决定是否要升级3.x.x （强烈建议升级）

## 交流群

- QQ交流群: 1群:815453846 2群:943964182
- Discord: <https://discord.gg/PbJhnZJKDd>

# 依赖
- Android版本 5.0+
- Python 3.8+

# 安装

```sh
pip install uiautomator2

# 检查是否安装成功，正常情况下会输出库的版本好
uiautomator2 version
# or: python -m uiautomator2 version
```

安装元素查看工具（可选，但是强烈推荐）

> 更详细的使用说明参考: https://github.com/uiautodev/uiautodev QQ:536481989


```sh
# 推荐: 通过 npx 启动（需要安装 Node.js），会自动打开浏览器
npx uiautodev -open

# 如果没有安装 Node.js，可直接从 https://get.uiauto.dev 下载对应平台的二进制文件运行

# 备选: 通过 pip 安装 Python 版本
pip install uiautodev
uiautodev
# or: python -m uiautodev
```

代替品: uiautomatorviewer, Appium Inspector

# 快速入门

准备一台开启了`开发者选项`的安卓手机，连接上电脑，确保执行`adb devices`可以看到连接上的设备。

打开python交互窗口。然后将下面的命令输入到窗口中。

```python
import uiautomator2 as u2

d = u2.connect() # 连接多台设备需要指定设备序列号
print(d.info)
# 期望输出
# {'currentPackageName': 'net.oneplus.launcher', 'displayHeight': 1920, 'displayRotation': 0, 'displaySizeDpX': 411, 'displaySizeDpY': 731, 'displayWidth': 1080, 'productName': 'OnePlus5', 'screenOn': True, 'sdkInt': 27, 'naturalOrientation': True}
```

脚本例子

```python
import uiautomator2 as u2

d = u2.connect('Q5S5T19611004599')
d.app_start('tv.danmaku.bili', stop=True) # 启动Bilibili
d.wait_activity('.MainActivityV2')
d.sleep(5) # 等待开屏广告消失
d.xpath('//*[@text="我的"]').click()
# 获取粉丝数量
fans_count = d.xpath('//*[@resource-id="tv.danmaku.bili:id/fans_count"]').text
print(f"粉丝数量: {fans_count}")
```

# 使用文档

## 连接设备

方法1: 使用设备序列号链接设备 例如序列号. `Q5S5T19611004599` (seen from `adb devices`)

```python
import uiautomator2 as u2

d = u2.connect('Q5S5T19611004599') # alias for u2.connect_usb('123456f')
print(d.info)
```

可以通过 `timeout`（秒，默认 `10`）指定连接超时，避免设备网络异常时一直等待。
该超时同时限制等待设备和连接阶段的 adb 操作时间；远程设备的 `adb connect`
会在超时时间内重试：

```python
d = u2.connect('10.0.0.1:5555', timeout=30)
```

方法2: 序列号可以通过环境变量传递 `ANDROID_SERIAL`


```python
# export ANDROID_SERIAL=Q5S5T19611004599
d = u2.connect()
```

方法3: 通过transport_id指定设备

```sh
$ adb devices -l
Q5S5T19611004599       device 0-1.2.2 product:ELE-AL00 model:ELE_AL00 device:HWELE transport_id:6
```

这里可以看到transport_id:6

> 也可以通过 adbutils.adb.list(extended=True)获取所有连接的transport_id
> 参考 https://github.com/openatx/adbutils

```python
import adbutils # 需要版本>=2.9.1
import uiautomator2 as u2
dev = adbutils.device(transport_id=6)
d = u2.connect(dev)
```

### u2.apk 在设备上的位置

设备端 server `u2.apk` 默认推送到 `/data/local/tmp/u2.apk`，启动命令使用
`CLASSPATH=/data/local/tmp/u2.apk`。部分设备上这个路径是一个目录（其他工具
或之前推送失败留下的），此时 adb push 会把文件写到
`/data/local/tmp/u2.apk/u2.apk`，并报 `Push not complete, expect pushed ...`。
现在推送前如果发现该路径是目录，会先删除它。

如果设备仍然拒绝推送（`adbutils.AdbError: FAIL`），uiautomator2 会删除目标文件
并重试一次；默认路径始终不可写时，本次连接会自动回退到
`/data/local/tmp/u2dir/u2.apk`。显式设置的 `U2_APK_PATH` 不会被覆盖。

如果设备上的风控软件会扫描 `/data/local/tmp`，或者该目录不可写，可以通过
环境变量 `U2_APK_PATH` 指定新的 apk 位置。整个值就是 apk 文件本身，父目录
不存在时会自动创建：

```sh
export U2_APK_PATH=/data/local/tmp/u2dir/u2.apk
```

```python
import uiautomator2 as u2
d = u2.connect() # u2.apk 会推送到 U2_APK_PATH，并用它作为 CLASSPATH
```

该值在创建设备连接时读取，推送和启动使用同一个路径。注意：若 apk 路径上
存在目录，会被递归删除，请不要在该目录里存放其他文件。

## 通过XPath操作元素

什么是XPath：

XPath 是一种在 XML 或 HTML 文档中定位内容的查询语言。它使用简单的语法规则建立从根节点到所需元素的路径。

基本语法：
- `/` - 从根节点开始选择
- `//` - 从当前节点开始选择任意位置
- `.` - 选择当前节点
- `..` - 选择当前节点的父节点
- `@` - 选择属性
- `[]` - 谓语表达式，用于过滤条件

通过[UIAutoDev](https://uiauto.dev)可以快速的生成XPath

常用用法

```python
d.xpath('//*[@text="私人FM"]').click()

# 语法糖
d.xpath('@personal-fm') # 等价于 d.xpath('//*[@resource-id="personal-fm"]')

sl = d.xpath("@com.example:id/home_searchedit") # sl为XPathSelector对象
sl.click()
sl.click(timeout=10) # 指定超时时间, 找不到抛出异常 XPathElementNotFoundError
sl.click_exists() # 存在即点击，返回是否点击成功
sl.click_exists(timeout=10) # 等待最多10s钟

# 等到对应的元素出现，返回XMLElement
# 默认的等待时间是10s
el = sl.wait()
el = sl.wait(timeout=15) # 等待15s, 没有找到会返回None

# 等待元素消失
sl.wait_gone()
sl.wait_gone(timeout=15)

# 跟wait用法类似，区别是如果没找到直接抛出 XPathElementNotFoundError 异常
el = sl.get()
el = sl.get(timeout=15)

sl.get_text() # 获取组件名
sl.set_text("") # 清空输入框
sl.set_text("hello world") # 输入框输入 hello world
```

更多用法参考 [XPath接口文档](XPATH_CN.md)

## 插件

- webview: https://github.com/YuYoungG/uiautomator2-webview
- flutter: https://github.com/assassinaj602/u2_flutter - Flutter 驱动插件，可定位并操作 Flutter 组件（如 `flutter.find_by_key("submit_btn").tap()`），解决原生视图层无法识别 Flutter 组件的问题。参见 [proposal #1191](https://github.com/openatx/uiautomator2/issues/1191)。
- manina: https://github.com/Manina-AI/uiautomator2-manina - 在截图上用一句话描述目标元素即可找到并点击（`Manina(d).click("蓝色的登录按钮")`），用于控件树够不到的目标：纯图标按钮、句子里的链接、WebView 里被合并的节点、画布和图表。附真机[测试报告](https://github.com/Manina-AI/uiautomator2-manina/blob/main/docs/test-report.zh-CN.md)。（云端 API，需付费 Key，$5 起充；截图会上传。）

为了保持项目的简洁与可扩展性，后续插件将以第三方库的形式接入。

## 通过UiAutomator接口操作元素

### 元素等待时长
设置元素查找等待时间（默认20s）

```python
d.implicitly_wait(10.0) # 也可以通过d.settings['wait_timeout'] = 10.0 修改
print("wait timeout", d.implicitly_wait()) # get default implicit wait

# 如果Settings 10s没有出现就抛出异常 UiObjectNotFoundError
d(text="Settings").click()
```

等待时长影响如下函数 `click`, `long_click`, `drag_to`, `get_text`, `set_text`, `clear_text`


### 获取设备信息

通过UiAutomator获取到的信息

```python
d.info
# Output
{'currentPackageName': 'com.android.systemui',
 'displayHeight': 1560,
 'displayRotation': 0,
 'displaySizeDpX': 360,
 'displaySizeDpY': 780,
 'displayWidth': 720,
 'naturalOrientation': True,
 'productName': 'ELE-AL00',
 'screenOn': True,
 'sdkInt': 29}
```

获取设备信息（基于adb shell getprop命令）

```python
print(d.device_info)
# output
{'arch': 'arm64-v8a',
 'brand': 'google',
 'model': 'sdk_gphone64_arm64',
 'sdk': 34,
 'serial': 'EMULATOR34X1X19X0',
 'version': 14}
```

获取屏幕物理尺寸 （依赖adb shell wm size)

```python
print(d.window_size())
# device upright output example: (1080, 1920)
# device horizontal output example: (1920, 1080)
```

获取当前App (依赖adb shell)

```python
print(d.app_current())
# Output example 1: {'activity': '.Client', 'package': 'com.netease.example', 'pid': 23710}
# Output example 2: {'activity': '.Client', 'package': 'com.netease.example'}
# Output example 3: {'activity': None, 'package': None}
```

等待Activity （依赖adb shell）

```python
d.wait_activity(".ApiDemos", timeout=10) # default timeout 10.0 seconds
# Output: true of false
```

获取设备序列号

```python
print(d.serial)
# output example: 74aAEDR428Z9
```

获取设备WLAN IP (依赖adb shell)

```python
print(d.wlan_ip)
# output example: 10.0.0.1 or None
```

### 剪贴板
设置粘贴板内容或获取内容

* clipboard/set_clipboard

    ```python
    # 设置剪贴板
    d.clipboard = 'hello-world'
    # or
    d.set_clipboard('hello-world', 'label')

    # 获取剪贴板
    # 依赖输入法(com.github.uiautomator2/.AdbKeyboard)
    d.set_input_ime()
    print(d.clipboard)
    ```

### Key Events

* Turn on/off screen

    ```python
    d.screen_on() # turn on the screen
    d.screen_off() # turn off the screen
    ```

* Get current screen status

    ```python
    d.info.get('screenOn')
    ```

* Press hard/soft key

    ```python
    d.press("home") # press the home key, with key name
    d.press("back") # press the back key, with key name
    d.press(0x07, 0x02) # press keycode 0x07('0') with META ALT(0x02)
    ```

* These key names are currently supported:

    - home
    - back
    - left
    - right
    - up
    - down
    - center
    - menu
    - search
    - enter
    - delete ( or del)
    - recent (recent apps)
    - volume_up
    - volume_down
    - volume_mute
    - camera
    - power

You can find all key code definitions at [Android KeyEvnet](https://developer.android.com/reference/android/view/KeyEvent.html)

* Unlock screen

    ```python
    d.unlock()
    # This is equivalent to
    # 1. press("power")
    # 2. swipe from left-bottom to right-top
    ```

### Gesture interaction with the device
* Click on the screen

    ```python
    d.click(x, y)
    ```

* Double click

    ```python
    d.double_click(x, y)
    d.double_click(x, y, 0.1) # default duration between two click is 0.1s
    ```

* Long click on the screen

    ```python
    d.long_click(x, y)
    d.long_click(x, y, 0.5) # long click 0.5s (default)
    ```

    默认以带时长的 click 注入长按。少数机型会忽略同一位置的第二次长按，传入
    `use_swipe=True` 可改用零距离 swipe，这些机型会把它当作一次新手势。该选项
    默认关闭，因为部分实现收到移动事件就会取消长按，在这些实现上可能退化为短按。
    `use_swipe=True` 时按压时长约为 `duration` 的 1.5 倍，即 `duration` 是下限：
    Android 长按阈值是 500ms，刚好压在阈值上的按压在较快的机型上可能被当成短按。

    ```python
    d.long_click(x, y, use_swipe=True)  # #810 的可选规避方案
    ```

* Swipe

    ```python
    d.swipe(sx, sy, ex, ey)
    d.swipe(sx, sy, ex, ey, 0.5) # swipe for 0.5s(default)
    ```

* SwipeExt 扩展功能

    ```python
    d.swipe_ext("right") # 手指右滑，4选1 "left", "right", "up", "down"
    d.swipe_ext("right", scale=0.9) # 默认0.9, 滑动距离为屏幕宽度的90%
    d.swipe_ext("right", box=(0, 0, 100, 100)) # 在 (0,0) -> (100, 100) 这个区域做滑动

    # 实践发现上滑或下滑的时候，从中点开始滑动成功率会高一些
    d.swipe_ext("up", scale=0.8) # 代码会vkk

    # 还可以使用Direction作为参数
    from uiautomator2 import Direction

    d.swipe_ext(Direction.FORWARD) # 页面下翻, 等价于 d.swipe_ext("up"), 只是更好理解
    d.swipe_ext(Direction.BACKWARD) # 页面上翻
    d.swipe_ext(Direction.HORIZ_FORWARD) # 页面水平右翻
    d.swipe_ext(Direction.HORIZ_BACKWARD) # 页面水平左翻
    ```

* Drag

    ```python
    d.drag(sx, sy, ex, ey)
    d.drag(sx, sy, ex, ey, 0.5) # swipe for 0.5s(default)

* Swipe points

    ```python
    # swipe from point(x0, y0) to point(x1, y1) then to point(x2, y2)
    # time will speed 0.2s between two points
    d.swipe_points([(x0, y0), (x1, y1), (x2, y2)], 0.2))
    ```

    多用于九宫格解锁，提前获取到每个点的相对坐标（这里支持百分比），
    更详细的使用参考这个帖子 [使用u2实现九宫图案解锁](https://testerhome.com/topics/11034)

* 单指触控与拖动（Beta）

    `move(x, y)` 默认立即发送一次 MOVE。跨度较大时，可滚动视图可能忽略这次移动。
    要模拟连续拖动，可以指定 `steps`，从同一屏幕上最近一次 `down` 或 `move`
    的位置开始，沿直线等距离发送多个 MOVE。

    ```python
    # 主屏，使用像素坐标
    drag = d.touch.down(360, 900).move(360, 300, steps=12).up(360, 300)
    if not drag.ok:
        print("有触控事件被拒绝")

    # 虚拟屏，使用相对于该屏宽高的坐标
    touch = d.display(5).touch  # 将 5 换成实际的屏幕 ID
    touch.down(0.5, 0.8).move(0.5, 0.2, steps=12, interval=0.025).up(0.5, 0.2)
    ```

    `steps` 是包含终点在内的 MOVE 次数，默认为 1。分多步移动前需要先调用 `down`。
    两次 MOVE 之间会等待 `interval` 秒（默认 0.02，设为 0 可取消等待），
    每次事件本身还需要一次 RPC。若注入返回 `False`，客户端会停止本次移动的剩余步骤。
    链的 `ok` 反映最近操作的屏幕是否注入成功。该屏幕的失败状态在 `up` 后保留，
    直到在同一屏幕上再次 `down`，并在 `d.touch` 和 `d.display(n).touch` 之间共享。
    每次访问都会创建新链。相对坐标范围为 [0, 1)，1 表示一个像素。

* 多点触控 / W3C actions（需要新版 u2.apk）

    `perform_actions` 执行 W3C WebDriver 动作序列，与 WebDriverAgent 的
    `POST /actions` 接口中的 `actions` 格式一致。每个 pointer 源对应一根手指；
    小于 1 的坐标按目标屏幕尺寸的百分比换算。

    ```python
    actions = [{
        "type": "pointer",
        "id": "finger1",
        "parameters": {"pointerType": "touch"},
        "actions": [
            {"type": "pointerMove", "duration": 0, "x": 0.4, "y": 0.5},
            {"type": "pointerDown", "button": 0},
            {"type": "pause", "duration": 100},
            {"type": "pointerMove", "duration": 100, "x": 0.3, "y": 0.5},
            {"type": "pointerUp", "button": 0},
        ],
    }]
    d.touch.perform_actions(actions)
    d.touch.perform_actions({"actions": actions})

    # 双指缩放也可以直接写成每根手指一条轨迹
    d.touch.perform_actions([[(0.4, 0.5), (0.3, 0.5)],
                             [(0.6, 0.5), (0.7, 0.5)]])

    # 虚拟屏可以直接传 display_id，或使用 display 句柄
    d.perform_actions(actions, display_id=5)
    d.display(5).touch.perform_actions(actions)
    ```

Note: click, swipe, drag operations support percentage position values. Example:

`d.long_click(0.5, 0.5)` means long click center of screen

### 屏幕相关接口
* Retrieve/Set device orientation

    The possible orientations:

    -   `natural` or `n`
    -   `left` or `l`
    -   `right` or `r`
    -   `upsidedown` or `u` (can not be set)

    ```python
    # retrieve orientation. the output could be "natural" or "left" or "right" or "upsidedown"
    orientation = d.orientation

    # WARNING: not pass testing in my TT-M1
    # set orientation and freeze rotation.
    # notes: setting "upsidedown" requires Android>=4.3.
    d.set_orientation('l') # or "left"
    d.set_orientation("l") # or "left"
    d.set_orientation("r") # or "right"
    d.set_orientation("n") # or "natural"
    ```

* Freeze/Un-freeze rotation

    ```python
    # freeze rotation
    d.freeze_rotation()
    # un-freeze rotation
    d.freeze_rotation(False)
    ```

* Take screenshot

    ```python
    # take screenshot and save to a file on the computer, require Android>=4.2.
    d.screenshot("home.jpg")

    # get PIL.Image formatted images. Naturally, you need pillow installed first
    image = d.screenshot() # default format="pillow", JPEG quality=80
    image.save("home.jpg") # or home.png. Currently, only png and jpg are supported

    # get opencv formatted images. Naturally, you need numpy and cv2 installed first
    import cv2
    image = d.screenshot(format='opencv')
    cv2.imwrite('home.jpg', image)

    # tune the JPEG quality (1-100) to trade file size for fidelity
    d.screenshot("small.jpg", quality=50)

    # quality=None asks the uiautomator server for a PNG instead of a JPEG, so
    # pixel colors stay exact. Save as .png, a .jpg save compresses again.
    image = d.screenshot(quality=None)
    image.save("lossless.png")
    ```

* Dump UI hierarchy

    ```python
    # get the UI hierarchy dump content
    xml = d.dump_hierarchy()

    # compressed=True: include not import nodes
    # pretty: format xml
    # max_depth: limit xml depth, default 50
    xml = d.dump_hierarchy(compressed=False, pretty=False, max_depth=50)

    # root_in_active=True: only dump the active window root
    xml = d.dump_hierarchy(root_in_active=True)
    ```

    窗口按从上到下的层级顺序输出，每个窗口的根节点带有 `window-type`
    （`AccessibilityWindowInfo.TYPE_*` 的值，例如 1 应用，2 输入法，3 系统）和
    `window-layer` 属性（值越大，窗口越靠上）。

* 多屏 / 虚拟屏（VirtualDisplay）

    Android 10+ 可以在运行时创建虚拟屏。坐标手势可以直接传 `display_id`，
    也可以用 `d.display(id)` 得到一个默认指向该屏幕的句柄：相对坐标（0~1）
    会按目标屏幕尺寸换算，而不是物理屏。副屏的 hierarchy、selector、xpath
    和按键需要 Android 11（API 30）以及支持多屏的新版 u2.apk。多点触控
    （`d.touch.perform_actions`，W3C `/actions` 格式）同样需要支持多指注入的
    新版 u2.apk。

    ```python
    # [{'id': 0, 'width': 1080, 'height': 2400},
    #  {'id': 5, 'width': 720, 'height': 1280}]
    d.displays()

    d.window_size(display_id=5)          # (720, 1280)
    d.click(0.5, 0.5, display_id=5)      # 屏幕 5 的中心，(360, 640)

    screen = d.display(5)
    screen.click(0.5, 0.5)
    screen.swipe(0.5, 0.8, 0.5, 0.2, duration=0.3)
    screen.touch.perform_actions([[(0.4, 0.5), (0.3, 0.5)],
                        [(0.6, 0.5), (0.7, 0.5)]])  # 屏幕 5 上的多点触控
    xml = screen.dump_hierarchy()
    screen(text="登录").click()
    screen.xpath('//*[@text="登录"]').click()
    screen.press("back")                 # 定向投给屏幕 5 的前台 App
    screen.keyevent("back")
    screen.long_press("back")
    screen.send_text("hello")            # 按键注入，不聚焦、不弹输入法
    screen.send_keys("hello")            # ASCII 按键注入；非 ASCII 用 ACTION_SET_TEXT
    screen.send_action()                 # 默认输入法动作，不切换全局输入法
    screen.swipe_ext("up")               # 滑动留在屏幕 5
    screen.ime_window()                  # None：屏幕 5 没有输入法窗口
    d.ime_window(0)                      # 主屏键盘矩形
    screen.get_display_flags()           # 原始 Display.getFlags() 位掩码
    screen.is_display_focus_isolated()   # 是否具备 TRUSTED|OWN_FOCUS|STEAL_TOP_FOCUS_DISABLED
    screen.app_start("com.tencent.mm")   # am start --display 5
    ```

    u2 也可以自己创建虚拟屏，并配置 flags、IME 策略和生命周期：

    ```python
    display_id = d.create_virtual_display(
        name="u2",                        # VirtualDisplay 名称（dumpsys display）
        width=1220, height=2712,          # 默认使用主屏尺寸
        dpi=320,                          # 0 = 按主屏自动缩放
        flags=(u2.VIRTUAL_DISPLAY_FLAG_OWN_FOCUS
               | u2.VIRTUAL_DISPLAY_FLAG_STEAL_TOP_FOCUS_DISABLED
               | u2.VIRTUAL_DISPLAY_FLAG_TRUSTED
               | u2.VIRTUAL_DISPLAY_FLAG_SUPPORTS_TOUCH
               | u2.VIRTUAL_DISPLAY_FLAG_OWN_DISPLAY_GROUP
               | u2.VIRTUAL_DISPLAY_FLAG_ALWAYS_UNLOCKED
               | u2.VIRTUAL_DISPLAY_FLAG_TOUCH_FEEDBACK_DISABLED
               | u2.VIRTUAL_DISPLAY_FLAG_DEVICE_DISPLAY_GROUP),
        destroy_content=True,             # False 时 App 挪到主屏而不是销毁
        system_decorations=False,         # True 加上 FLAG_SHOULD_SHOW_SYSTEM_DECORATIONS
        ime_policy=u2.DISPLAY_IME_POLICY_LOCAL,  # None 保持平台默认策略
    )
    d.resize_virtual_display(display_id, 1220, 2712, 320)
    d.set_virtual_display_rotation(display_id, 1)  # Surface.ROTATION_90，Android 16+
    d.release_virtual_display(display_id)
    ```

    `VIRTUAL_DISPLAY_FLAG_*` 常量全部导出（`PUBLIC`、`PRESENTATION`、
    `SECURE`、`OWN_CONTENT_ONLY`、`AUTO_MIRROR`、
    `CAN_SHOW_WITH_INSECURE_KEYGUARD`、`SUPPORTS_TOUCH`、
    `ROTATES_WITH_CONTENT`、`DESTROY_CONTENT_ON_REMOVAL`、
    `SHOULD_SHOW_SYSTEM_DECORATIONS`、`TRUSTED`、`OWN_DISPLAY_GROUP`、
    `ALWAYS_UNLOCKED`、`TOUCH_FEEDBACK_DISABLED`、`OWN_FOCUS`、
    `DEVICE_DISPLAY_GROUP`、`STEAL_TOP_FOCUS_DISABLED`、
    `ALLOWS_CONTENT_MODE_SWITCH`）。不传 `flags` 时使用默认的焦点隔离组合；
    `destroy_content` / `system_decorations` 为 true 时把对应位或进去。
    server 会挂一块内部 surface 并持续消费，保证虚拟屏处于亮屏状态；IME
    策略在创建后通过 `setDisplayImePolicy` 应用，创建或策略被拒绝时会释放
    该虚拟屏。旧 u2.apk 会抛 `RPCUnknownError`；
    `set_virtual_display_rotation` 在 Android 16（API 36）之前返回 `False`。

    Android 13（API 33）及以上，server 会解析该屏前台 App 的 uid 并调用平台的
    定向注入：目标 App 不在焦点时事件会被丢弃，`press()`、`keyevent()` 和
    `long_press()` 返回 `False`，绝不会回退到 `input -d keyevent`——该命令
    按全局输入焦点路由，可能打到主屏输入法。副屏拿不到 focused uid 时同样
    返回未发送；系统更低时 server 仍只给事件打 displayId 标签。旧 u2.apk
    没有定向按键 RPC 时会抛带升级提示的 `RPCUnknownError`。

    虚拟屏承载不了系统输入法：让其中的 `EditText` 获得焦点会请求显示键盘，
    而键盘会出现在某块屏幕上。显示器的 IME 策略决定它去哪：
    `DISPLAY_IME_POLICY_LOCAL`（0）在支持系统
    装饰的虚拟屏上把键盘显示在虚拟屏本地，主屏焦点不受影响；
    `DISPLAY_IME_POLICY_FALLBACK_DISPLAY`（1，虚拟屏的平台默认值）把键盘
    放到物理屏；`DISPLAY_IME_POLICY_HIDE`（2）则完全不显示键盘。虚拟屏能承载
    输入法时用 LOCAL 即可；没有系统装饰的虚拟屏用 HIDE 最稳妥：

    ```python
    d.set_display_ime_policy(5, u2.DISPLAY_IME_POLICY_HIDE)
    d.get_display_ime_policy(5)          # 2 == DISPLAY_IME_POLICY_HIDE
    screen.set_display_ime_policy(u2.DISPLAY_IME_POLICY_HIDE)
    ```

    返回 `True` 表示平台回读到了设置的策略：hide 需要 Android 12（API 31），
    更低版本只有 `setShouldShowIme`（local/fallback，没有 hide），个别 ROM
    会忽略设置，所以 `False` 时请继续用 `ime_window(0)` 验证键盘状态。
    主屏（display 0）不允许设置：它的策略由平台决定。设置 hide 后文字输入
    不受影响：`send_keys` 对 focused 输入框里的 ASCII 走定向按键注入，非
    ASCII 才回退到不点击输入框的 `ACTION_SET_TEXT`，都不会请求键盘。如果
    回读到的 display flags 缺少焦点隔离，`set_display_ime_policy` 和
    `create_virtual_display` 会发出 `UserWarning`，避免把“键盘已隐藏”
    误当成“焦点已隔离”。

    IME policy ≠ 焦点隔离。虚拟屏只有同时带
    `FLAG_TRUSTED | FLAG_OWN_FOCUS | FLAG_STEAL_TOP_FOCUS_DISABLED`（三者缺一
    不可，Android 14 / API 34+）才不会抢走主屏输入焦点。只有 `OWN_FOCUS` 时，
    在副屏启动 App 会让它成为顶层焦点屏，把主屏的 IME client 解绑：键盘消失，
    点主屏输入框也拉不回来，必须重启主屏 Activity。这些 flag 只能在建屏时
    指定：u2 可以用 `create_virtual_display()` 带着它们建屏，也可以用
    `get_display_flags()` / `is_display_focus_isolated()` 回读任意屏幕的标志；
    同时注意 Android 12/13 即使 flag 齐全，焦点仍可能短暂丢失。
    副屏的坐标手势本来就注入带 displayId 的 MotionEvent（不是 shell input），
    现在还带上 `MotionEvent.FLAG_NO_FOCUS_CHANGE`，点击不会触发窗口/焦点切换。
    回读到 HIDE 并不代表 IME client 已隔离：请继续观察 `ime_window(0)` 和
    `is_display_focus_isolated()`。

    副屏 `send_keys` 对 focused 可编辑节点里的 ASCII 走定向按键注入（与
    `send_text` 同路径），不聚焦、不启动 IME 会话；非 ASCII 才回退到该屏
    第一个 `EditText` 的 ACTION_SET_TEXT，且不点击输入框。
    `screen(className="android.widget.EditText").set_text(...)` 也可以直接使用，
    因为 ACTION_SET_TEXT 不要求焦点，server 在副屏上会跳过聚焦点击。
    `send_action()` 在副屏走定向输入法按键，执行输入框默认动作，不切换全局
    默认输入法；按键注入无法携带具体 action code，显式动作码在副屏会被拒绝。
    `swipe_ext` 和 `xpath.scroll_to` 也都会留在该屏幕。

    `app_stop(package)` 仍然是包级别的：Android 只给启动 Activity 提供了
    `--display`，强制停止没有屏幕参数。指定 display 时，`app_start` 不会走
    无法选择屏幕的 monkey 回退，而是使用 `am start --display`。

* Open notification or quick settings

    ```python
    d.open_notification()
    d.open_quick_settings()
    ```

### Selector

Selector is a handy mechanism to identify a specific UI object in the current window.

```python
# Select the object with text 'Clock' and its className is 'android.widget.TextView'
d(text='Clock', className='android.widget.TextView')
# Make selector reusable
from uiautomator2 import Selector
clock_icon = Selector(text='Clock', className='android.widget.TextView')
# Use selector as positional argument
d(clock_icon)
# Use selector as keyword argument
d(selector=clock_icon)
```

Selector supports below parameters. Refer to [UiSelector Java doc](http://developer.android.com/tools/help/uiautomator/UiSelector.html) for detailed information.

*  `text`, `textContains`, `textMatches`, `textStartsWith`
*  `className`, `classNameMatches`
*  `description`, `descriptionContains`, `descriptionMatches`, `descriptionStartsWith`
*  `checkable`, `checked`, `clickable`, `longClickable`
*  `scrollable`, `enabled`,`focusable`, `focused`, `selected`
*  `packageName`, `packageNameMatches`
*  `resourceId`, `resourceIdMatches`
*  `index`, `instance`

#### Children and siblings

* children

  ```python
  # get the children or grandchildren
  d(className="android.widget.ListView").child(text="Bluetooth")
  ```

* siblings

  ```python
  # get siblings
  d(text="Google").sibling(className="android.widget.ImageView")
  ```

* children by text or description or instance

  ```python
  # get the child matching the condition className="android.widget.LinearLayout"
  # and also its children or grandchildren with text "Bluetooth"
  d(className="android.widget.ListView", resourceId="android:id/list") \
   .child_by_text("Bluetooth", className="android.widget.LinearLayout")

  # get children by allowing scroll search
  d(className="android.widget.ListView", resourceId="android:id/list") \
   .child_by_text(
      "Bluetooth",
      allow_scroll_search=True,
      className="android.widget.LinearLayout"
    )
  ```

  When `allow_scroll_search=True` reaches the end without finding a match,
  the returned object's `.exists` is `False` instead of raising
  `UiObjectNotFoundError`.

  - `child_by_description` is to find children whose grandchildren have
      the specified description, other parameters being similar to `child_by_text`.

  - `child_by_instance` is to find children with has a child UI element anywhere
      within its sub hierarchy that is at the instance specified. It is performed
      on visible views **without scrolling**.

  See below links for detailed information:

  -   [UiScrollable](http://developer.android.com/tools/help/uiautomator/UiScrollable.html), `getChildByDescription`, `getChildByText`, `getChildByInstance`
  -   [UiCollection](http://developer.android.com/tools/help/uiautomator/UiCollection.html), `getChildByDescription`, `getChildByText`, `getChildByInstance`

  Above methods support chained invoking, e.g. for below hierarchy

  ```xml
  <node index="0" text="" resource-id="android:id/list" class="android.widget.ListView" ...>
    <node index="0" text="WIRELESS & NETWORKS" resource-id="" class="android.widget.TextView" .../>
    <node index="1" text="" resource-id="" class="android.widget.LinearLayout" ...>
      <node index="1" text="" resource-id="" class="android.widget.RelativeLayout" ...>
        <node index="0" text="Wi‑Fi" resource-id="android:id/title" class="android.widget.TextView" .../>
      </node>
      <node index="2" text="ON" resource-id="com.android.settings:id/switchWidget" class="android.widget.Switch" .../>
    </node>
    ...
  </node>
  ```
  ![settings](https://raw.github.com/xiaocong/uiautomator/master/docs/img/settings.png)

  To click the switch widget right to the TextView 'Wi‑Fi', we need to select the switch widgets first. However, according to the UI hierarchy, more than one switch widgets exist and have almost the same properties. Selecting by className will not work. Alternatively, the below selecting strategy would help:

  ```python
  d(className="android.widget.ListView", resourceId="android:id/list") \
    .child_by_text("Wi‑Fi", className="android.widget.LinearLayout") \
    .child(className="android.widget.Switch") \
    .click()
  ```

* relative positioning

  Also we can use the relative positioning methods to get the view: `left`, `right`, `top`, `bottom`.

  -   `d(A).left(B)`, selects B on the left side of A.
  -   `d(A).right(B)`, selects B on the right side of A.
  -   `d(A).up(B)`, selects B above A.
  -   `d(A).down(B)`, selects B under A.

  So for above cases, we can alternatively select it with:

  ```python
  ## select "switch" on the right side of "Wi‑Fi"
  d(text="Wi‑Fi").right(className="android.widget.Switch").click()
  ```

* Multiple instances

  Sometimes the screen may contain multiple views with the same properties, e.g. text, then you will
  have to use the "instance" property in the selector to pick one of qualifying instances, like below:

  ```python
  d(text="Add new", instance=0)  # which means the first instance with text "Add new"
  ```

  In addition, uiautomator2 provides a list-like API (similar to jQuery):

  ```python
  # get the count of views with text "Add new" on current screen
  d(text="Add new").count

  # same as count property
  len(d(text="Add new"))

  # get the instance via index
  d(text="Add new")[0]
  d(text="Add new")[1]
  ...

  # iterator
  for view in d(text="Add new"):
      view.info  # ...
  ```

  **Notes**: when using selectors in a code block that walk through the result list, you must ensure that the UI elements on the screen
  keep unchanged. Otherwise, when Element-Not-Found error could occur when iterating through the list.

#### Get the selected ui object status and its information
* Check if the specific UI object exists

    ```python
    d(text="Settings").exists # True if exists, else False
    d.exists(text="Settings") # alias of above property.

    # advanced usage
    d(text="Settings").exists(timeout=3) # wait Settings appear in 3s, same as .wait(3)
    ```

* Retrieve the info of the specific UI object

    ```python
    d(text="Settings").info
    ```

    Below is a possible output:

    ```
    { u'contentDescription': u'',
    u'checked': False,
    u'scrollable': False,
    u'text': u'Settings',
    u'packageName': u'com.android.launcher',
    u'selected': False,
    u'enabled': True,
    u'bounds': {u'top': 385,
                u'right': 360,
                u'bottom': 585,
                u'left': 200},
    u'className': u'android.widget.TextView',
    u'focused': False,
    u'focusable': True,
    u'clickable': True,
    u'editable': False,
    u'chileCount': 0,
    u'longClickable': True,
    u'visibleBounds': {u'top': 385,
                        u'right': 360,
                        u'bottom': 585,
                        u'left': 200},
    u'checkable': False
    }
    ```

* Get/Set/Clear text of an editable field (e.g., EditText widgets)

    ```python
    d(text="Settings").text  # 获取控件文本，等同于 get_text()
    d(text="Settings").set_text("My text...")  # set the text
    d(text="Settings").clear_text()  # clear the text
    ```

* Get Widget center point

    ```python
    x, y = d(text="Settings").center()
    # x, y = d(text="Settings").center(offset=(0, 0)) # left-top x, y
    ```

* Take screenshot of widget

    ```python
    im = d(text="Settings").screenshot()
    im.save("settings.jpg")
    ```

#### Perform the click action on the selected UI object
* Perform click on the specific   object

    ```python
    # click on the center of the specific ui object
    d(text="Settings").click()

    # wait element to appear for at most 10 seconds and then click
    d(text="Settings").click(timeout=10)

    # click with offset(x_offset, y_offset)
    # click_x = x_offset * width + x_left_top
    # click_y = y_offset * height + y_left_top
    d(text="Settings").click(offset=(0.5, 0.5)) # Default center
    d(text="Settings").click(offset=(0, 0)) # click left-top
    d(text="Settings").click(offset=(1, 1)) # click right-bottom

    # click when exists in 10s, default timeout 0s
    clicked = d(text='Skip').click_exists(timeout=10.0)

    # click until element gone, return bool
    is_gone = d(text="Skip").click_gone(maxretry=10, interval=1.0) # maxretry default 10, interval default 1.0
    ```

* Perform long click on the specific UI object

    ```python
    # long click on the center of the specific UI object
    d(text="Settings").long_click()
    ```

#### Gesture actions for the specific UI object
* Drag the UI object towards another point or another UI object

    ```python
    # notes : drag can not be used for Android<4.3.
    # drag the UI object to a screen point (x, y), in 0.5 second
    d(text="Settings").drag_to(x, y, duration=0.5)
    # drag the UI object to (the center position of) another UI object, in 0.25 second
    d(text="Settings").drag_to(text="Clock", duration=0.25)
    ```

* Swipe from the center of the UI object to its edge

    Swipe supports 4 directions:

    - left
    - right
    - top
    - bottom

    ```python
    d(text="Settings").swipe("right")
    d(text="Settings").swipe("left", steps=10)
    d(text="Settings").swipe("up", steps=20) # 1 steps is about 5ms, so 20 steps is about 0.1s
    d(text="Settings").swipe("down", steps=20)
    ```

* Two-point gesture from one point to another

  ```python
  d(text="Settings").gesture((sx1, sy1), (sx2, sy2), (ex1, ey1), (ex2, ey2))
  ```

* Two-point gesture on the specific UI object

  Supports two gestures:
  - `In`, from edge to center
  - `Out`, from center to edge

  ```python
  # notes : pinch can not be set until Android 4.3.
  # from edge to center. here is "In" not "in"
  d(text="Settings").pinch_in(percent=100, steps=10)
  # from center to edge
  d(text="Settings").pinch_out()
  ```

* Wait until the specific UI appears or disappears

    ```python
    # wait until the ui object appears
    d(text="Settings").wait(timeout=3.0) # return bool
    # wait until the ui object gone
    d(text="Settings").wait_gone(timeout=1.0)
    ```

    The default timeout is 20s. see **global settings** for more details

* Perform fling on the specific ui object(scrollable)

  Possible properties:
  - `horiz` or `vert`
  - `forward` or `backward` or `toBeginning` or `toEnd`

  ```python
  # fling forward(default) vertically(default)
  d(scrollable=True).fling()
  # fling forward horizontally
  d(scrollable=True).fling.horiz.forward()
  # fling backward vertically
  d(scrollable=True).fling.vert.backward()
  # fling to beginning horizontally
  d(scrollable=True).fling.horiz.toBeginning(max_swipes=1000)
  # fling to end vertically
  d(scrollable=True).fling.toEnd()
  ```

* Perform scroll on the specific ui object(scrollable)

  Possible properties:
  - `horiz` or `vert`
  - `forward` or `backward` or `toBeginning` or `toEnd`, or `to`

  ```python
  # scroll forward(default) vertically(default)
  d(scrollable=True).scroll(steps=10)
  # scroll forward horizontally
  d(scrollable=True).scroll.horiz.forward(steps=100)
  # scroll backward vertically
  d(scrollable=True).scroll.vert.backward()
  # scroll to beginning horizontally
  d(scrollable=True).scroll.horiz.toBeginning(steps=100, max_swipes=1000)
  # scroll to end vertically
  d(scrollable=True).scroll.toEnd()
  # scroll forward vertically until specific ui object appears
  d(scrollable=True).scroll.to(text="Security")
  ```

  滚动长列表时，可以给任意 `scroll` 操作传入 `http_timeout`，指定每次 HTTP
  请求的超时时间（单位为秒，须大于零且不超过 2147483.647）。省略或传入 `None` 时使用默认值。
  请求超时后，客户端会尝试重启 uiautomator 服务，并重试一次请求。
  这可能中断当前手势或重复滚动。元素等待时间保持不变。

  ```python
  d(scrollable=True).scroll.to(text="Security", http_timeout=600)
  ```

### 输入法

> 输入法（`com.github.uiautomator2/.AdbKeyboard`）已内置在 `u2.apk` 中，`uiautomator2 init` 或 `d.set_input_ime()` 会自动安装，无需另外安装输入法 APK。

```python
d.send_keys("你好123abcEFG")
d.send_keys("你好123abcEFG", clear=True)

d.send_text("Hello123abcEFG") # 按键注入文字，不聚焦、不弹输入法（仅 ASCII）

d.clear_text() # 清除输入框所有内容

d.send_action() # 根据输入框的需求，自动执行回车、搜索等指令, Added in version 3.1
# 也可以指定发送的输入法action, eg: d.send_action("search") 支持 go, search, send, next, done, previous
# 显式动作码走全局 AdbKeyboard，屏幕句柄只支持 send_action() / 0

d.hide_keyboard() # 隐藏输入法
```

输入法send_keys的时候，优先使用剪贴板进行输入：它会先读取当前剪贴板，粘贴文本后再尽力恢复之前的文本（仅恢复文本类型的剪贴板，非文本内容会被替换为空内容）。如果剪贴板接口无法使用，会安装 `u2.apk` 内置的输入法进行输入。


```python
print(d.current_ime()) # 获取当前输入法ID
```

> 更多参考: [IME_ACTION_CODE](https://developer.android.com/reference/android/view/inputmethod/EditorInfo)

### Toast
```python
print(d.last_toast) # get last toast, if not toast return None
d.clear_toast()
```

### WatchContext (废弃)
注: 这里不是很推荐用这个接口，最好点击元素前检查一下是否有弹窗

目前的这个watch_context是用threading启动的，每2s检查一次
目前还只有click这一种触发操作

```python
with d.watch_context() as ctx:
    # 当同时出现 （立即下载 或 立即更新）和 取消 按钮的时候，点击取消
    ctx.when("^立即(下载|更新)").when("取消").click()
    ctx.when("同意").click()
    ctx.when("确定").click()
    # 上面三行代码是立即执行完的，不会有什么等待

    ctx.wait_stable() # 开启弹窗监控，并等待界面稳定（两个弹窗检查周期内没有弹窗代表稳定）

    # 使用call函数来触发函数回调
    # call 支持两个参数，d和el，不区分参数位置，可以不传参，如果传参变量名不能写错
    # eg: 当有元素匹配仲夏之夜，点击返回按钮
    ctx.when("仲夏之夜").call(lambda d: d.press("back"))
    ctx.when("确定").call(lambda el: el.click())

    # 其他操作

# 为了方便也可以使用代码中默认的弹窗监控逻辑
# 下面是目前内置的默认逻辑，可以加群at群主，增加新的逻辑，或者直接提pr
    # when("继续使用").click()
    # when("移入管控").when("取消").click()
    # when("^立即(下载|更新)").when("取消").click()
    # when("同意").click()
    # when("^(好的|确定)").click()
with d.watch_context(builtin=True) as ctx:
    # 在已有的基础上增加
    ctx.when("@tb:id/jview_view").when('//*[@content-desc="图片"]').click()

    # 其他脚本逻辑
```

另外一种写法

```python
ctx = d.watch_context()
ctx.when("设置").click()
ctx.wait_stable() # 等待界面不在有弹窗了

ctx.close()
```

### 全局设置

```python
u2.HTTP_TIMEOUT = 60 # 默认值60s, http默认请求超时时间
```

其他的配置，目前已大部分集中到 `d.settings` 中，根据后期的需求配置可能会有增减。

```python
print(d.settings)
{'operation_delay': (0, 0),
 'operation_delay_methods': ['click', 'swipe'],
 'wait_timeout': 20.0}

# 配置点击前延时0.5s，点击后延时1s
d.settings['operation_delay'] = (.5, 1)

# 修改延迟生效的方法
# 其中 double_click, long_click 都对应click
d.settings['operation_delay_methods'] = ['click', 'swipe', 'drag', 'press']
d.settings['wait_timeout'] = 20.0 # 默认控件等待时间（原生操作，xpath插件的等待时间）

d.settings['max_depth'] = 50 # 默认50，限制dump_hierarchy返回的元素层级
```

对于随着版本升级，设置过期的配置时，会提示Deprecated，但是不会抛异常。

```bash
>>> d.settings['click_before_delay'] = 1
[W 200514 14:55:59 settings:72] d.settings[click_before_delay] deprecated: Use operation_delay instead
```

UiAutomator中的超时设置(隐藏方法)

```python
>> d.jsonrpc.getConfigurator()
{'actionAcknowledgmentTimeout': 500,
 'keyInjectionDelay': 0,
 'scrollAcknowledgmentTimeout': 200,
 'waitForIdleTimeout': 0,
 'waitForSelectorTimeout': 0}

>> d.jsonrpc.setConfigurator({"waitForIdleTimeout": 100})
{'actionAcknowledgmentTimeout': 500,
 'keyInjectionDelay': 0,
 'scrollAcknowledgmentTimeout': 200,
 'waitForIdleTimeout': 100,
 'waitForSelectorTimeout': 0}
```

为了防止客户端程序响应超时，`waitForIdleTimeout`和`waitForSelectorTimeout`目前已改为`0`

Refs: [Google uiautomator Configurator](https://developer.android.com/reference/android/support/test/uiautomator/Configurator)

## 应用管理
This part showcases how to perform app management

### 安装应用
We only support installing an APK from a URL

```python
d.app_install('http://some-domain.com/some.apk')
```

### 启动应用
```python
# 默认的这种方法是先通过atx-agent解析apk包的mainActivity，然后调用am start -n $package/$activity启动
d.app_start("com.example.hello_world")

# 使用 monkey -p com.example.hello_world -c android.intent.category.LAUNCHER 1 启动
# 这种方法有个副作用，它自动会将手机的旋转锁定给关掉
d.app_start("com.example.hello_world", use_monkey=True) # start with package name

# 通过指定main activity的方式启动应用，等价于调用am start -n com.example.hello_world/.MainActivity
d.app_start("com.example.hello_world", ".MainActivity")
```

### 停止应用

```python
# equivalent to `am force-stop`, thus you could lose data
d.app_stop("com.example.hello_world")
# equivalent to `pm clear`
d.app_clear('com.example.hello_world')
```

### 停止所有应用
```python
# stop all
d.app_stop_all()
# stop all app except for com.examples.demo
d.app_stop_all(excludes=['com.examples.demo'])
```

### 获取应用信息
```python
d.app_info("com.examples.demo")
# expect output
#{
#    "mainActivity": "com.github.uiautomator.MainActivity",
#    "label": "ATX",
#    "versionName": "1.1.7",
#    "versionCode": 1001007,
#    "size":1760809
#}

# save app icon
img = d.app_icon("com.examples.demo")
img.save("icon.png")
```

### 列出所有运行的应用
```python
d.app_list_running()
# expect output
# ["com.xxxx.xxxx", "com.github.uiautomator", "xxxx"]
```

### 等待应用运行
```python
pid = d.app_wait("com.example.android") # 等待应用运行, return pid(int)
if not pid:
    print("com.example.android is not running")
else:
    print("com.example.android pid is %d" % pid)

d.app_wait("com.example.android", front=True) # 等待应用前台运行
d.app_wait("com.example.android", timeout=20.0) # 最长等待时间20s（默认）
```

### 拉取和推送文件
* push a file to the device

    ```python
    # push to a folder
    d.push("foo.txt", "/sdcard/")
    # push and rename
    d.push("foo.txt", "/sdcard/bar.txt")
    # push fileobj
    with open("foo.txt", 'rb') as f:
        d.push(f, "/sdcard/")
    # push and change file access mode
    d.push("foo.sh", "/data/local/tmp/", mode=0o755)
    ```

* pull a file from the device

    ```python
    d.pull("/sdcard/tmp.txt", "tmp.txt")

    # FileNotFoundError will raise if the file is not found on the device
    d.pull("/sdcard/some-file-not-exists.txt", "tmp.txt")
    ```

### 其他应用操作

```python
# grant all the permissions
d.app_auto_grant_permissions("io.appium.android.apis")

# open scheme
d.open_url("appname://appnamehost")
# same as
# adb shell am start -a android.intent.action.VIEW -d "appname://appnamehost"
```

### Session (Beta)
Session represent an app lifecycle. Can be used to start app, detect app crash.

* Launch and close app

    ```python
    sess = d.session("com.netease.cloudmusic") # start 网易云音乐
    sess.close() # 停止网易云音乐
    sess.restart() # 冷启动网易云音乐
    ```

* Use python `with` to launch and close app

    ```python
    with d.session("com.netease.cloudmusic") as sess:
        sess(text="Play").click()
    ```

* Attach to the running app

    ```python
    # launch app if not running, skip launch if already running
    sess = d.session("com.netease.cloudmusic", attach=True)
    ```

* Detect app crash

    ```python
    # When app is still running
    sess(text="Music").click() # operation goes normal

    # If app crash or quit
    sess(text="Music").click() # raise SessionBrokenError
    # other function calls under session will raise SessionBrokenError too
    ```

    ```python
    # check if session is ok.
    # Warning: function name may change in the future
    sess.running() # True or False
    ```


## 其他接口

### 停止后台HTTP服务
通常情况下Python程序退出了，UiAutomation就退出了。
不过也可以通过接口的方法停止服务

```python
d.stop_uiautomator()
```

### 开启调试
打印出代码背后的HTTP请求信息

```python
>>> d.debug = True
>>> d.info
12:32:47.182 $ curl -X POST -d '{"jsonrpc": "2.0", "id": "b80d3a488580be1f3e9cb3e926175310", "method": "deviceInfo", "params": {}}' 'http://127.0.0.1:54179/jsonrpc/0'
12:32:47.225 Response >>>
{"jsonrpc":"2.0","id":"b80d3a488580be1f3e9cb3e926175310","result":{"currentPackageName":"com.android.mms","displayHeight":1920,"displayRotation":0,"displaySizeDpX":360,"displaySizeDpY":640,"displayWidth":1080,"productName"
:"odin","screenOn":true,"sdkInt":25,"naturalOrientation":true}}
<<< END
```

```python
from uiautomator2 import enable_pretty_logging
enable_pretty_logging()
```

Or

```
logger = logging.getLogger("uiautomator2")
# setup logger
```

## 命令行功能
其中的`$device_ip`代表设备的ip地址

如需指定设备需要传入`--serial` 如 `python3 -m uiautomator2 --serial bff1234 <SubCommand>`, SubCommand为子命令（screenshot, current 等）

> 1.0.3 Added: `python3 -m uiautomator2` equals to `uiautomator2`

- screenshot: 截图

    ```bash
    $ uiautomator2 screenshot screenshot.jpg
    ```

- current: 获取当前包名和activity

    ```bash
    $ uiautomator2 current
    {
        "package": "com.android.browser",
        "activity": "com.uc.browser.InnerUCMobile",
        "pid": 28478
    }
    ```

- uninstall： Uninstall app

    ```bash
    $ uiautomator2 uninstall <package-name> # 卸载一个包
    $ uiautomator2 uninstall <package-name-1> <package-name-2> # 卸载多个包
    $ uiautomator2 uninstall --all # 全部卸载
    ```

- stop: Stop app

    ```bash
    $ uiautomator2 stop com.example.app # 停止一个app
    $ uiautomator2 stop --all # 停止所有的app
    ```

- doctor:

    ```bash
    $ uiautomator2 doctor
    [I 2024-04-25 19:53:36,288 __main__:101 pid:15596] uiautomator2 is OK
    ```


# Agent CLI
`u2cli` 是一个轻量的命令行封装，适合在 agent 工作流里直接查看、控制设备，不需要额外写 Python 代码。

## Skill

这个仓库同时提供了一个用于 Android 设备自动化的 Copilot Skill。安装好 `uiautomator2` 之后，可以通过 `npx` 或 `gh` 安装仓库内置的 `uiautomator2` skill：

```sh
npx skills add https://github.com/openatx/uiautomator2 --skill uiautomator2

# 或者
gh skill install https://github.com/openatx/uiautomator2 skills/uiautomator2
```

这个 skill 底层调用的是 `u2cli`，所以请先确保当前环境里已经执行过 `pip install uiautomator2`。

```sh
u2cli device-info
u2cli screenshot screen.png
u2cli dump-hierarchy
u2cli click --text Settings
```

CLI 会通过本地 `u2cli` server 处理请求。普通命令会在需要时自动启动 server，也可以手动管理：

```sh
u2cli start-server
u2cli server-status
u2cli kill-server
```

server 内部维护设备注册表，并按序列号和端口复用已经建立的设备连接。对于连续执行多条 CLI 命令的场景，这样可以让设备只连接一次，后续都交给 server 处理，避免每条命令重复连接同一台设备。

## Google UiAutomator 2.0和1.x的区别
https://www.cnblogs.com/insist8089/p/6898181.html

- 新增接口：UiObject2、Until、By、BySelector
- 引入方式：2.0中，com.android.uiautomator.core.* 引入方式被废弃。改为android.support.test.uiautomator
- 构建系统：Maven 和/或 Ant（1.x）；Gradle（2.0）
- 产生的测试包的形式：从zip /jar（1.x） 到 apk（2.0）
- 在本地环境以adb命令运行UIAutomator测试，启动方式的差别：
  adb shell uiautomator runtest UiTest.jar -c package.name.ClassName（1.x）
  adb shell am instrument -e class com.example.app.MyTest
  com.example.app.test/android.support.test.runner.AndroidJUnitRunner（2.0）
- 能否使用Android服务及接口？ 1.x~不能；2.0~能。
- og输出？ 使用System.out.print输出流回显至执行端（1.x）； 输出至Logcat（2.0）
- 执行？测试用例无需继承于任何父类，方法名不限，使用注解 Annotation进行（2.0）;  需要继承UiAutomatorTestCase，测试方法需要以test开头(1.x)


## 依赖项目
- [![PyPI](https://img.shields.io/pypi/v/adbutils.svg?label=adbutils)](https://github.com/openatx/adbutils)
- [![GitHub tag (latest SemVer)](https://img.shields.io/github/tag/openatx/android-uiautomator-server.svg?label=android-uiautomator-server)](https://github.com/openatx/android-uiautomator-server) 已迁移到私有仓库，需要合作开发进QQ群联系群主

# Contributors

[contributors](../../graphs/contributors)

# 其他优秀的项目

- https://github.com/ecnusse/Kea2: 面向安卓的自动化界面遍历与脚本协同测试框架
- https://github.com/atinfo/awesome-test-automation 所有优秀测试框架的集合，包罗万象
- [google/mobly](https://github.com/google/mobly) 谷歌内部的测试框架，虽然我不太懂，但是感觉很好用
- https://github.com/zhangzhao4444/Maxim 基于Uiautomator的monkey
- http://www.sikulix.com/ 基于图像识别的自动化测试框架，非常的老牌
- http://airtest.netease.com/ 本项目的前身，后来被网易广州团队接手并继续优化。实现有一个不错的IDE (archived)
- https://benchfleet.com BenchFleet：在一台电脑上运行和自动化多台真实安卓手机的桌面应用，使用 uiautomator2 读取并操作每台手机的界面，用于工作流、测试和 AI 代理（商业软件，3 台手机以内免费）

排名有先后，欢迎补充

# LICENSE
[MIT](LICENSE)
