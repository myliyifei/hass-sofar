# CLAUDE.md

## 项目概述

苏法尔（Sofar）Wi-Fi 水泵的 Home Assistant 自定义集成，域名 `sofar_pump`。协议来自对微信小程序「苏法尔智控」的抓包。云端是 open-iita（铱塔智联，现名禹霖科技）部署在 `prd-factory.openiita.com` 的实例，接口风格和 yudao / ruoyi-vue-pro 一样。已验证机型：灯塔系列 V4-65 PRO（productKey `k90WIFI`）。

## 接口

所有请求都带 `tenant-id: 1`、`app: 1`、`lang: cn`；登录以后再加 `Authorization: Bearer <accessToken>`。外层返回 `{code: 0, data, msg}`，`/openiita/*` 接口的 data 里还会再套一层 `{code: 200, data}`。

| 用途 | 请求 |
|---|---|
| 登录 | `POST /admin-api/system/auth/login` `{"username": 用户名（小程序里显示的一长串数字，不是手机号；用手机号登录会失败）, "password": 明文, "deptId": 2}` → accessToken（30 天）。账号或密码错误时返回 code `1002000000` |
| 设备列表 | `POST /app-api/mobile/device/getMyDeviceList` `{}` → `deviceId`（形如 `ESP32` + MAC）、name、model |
| 状态快照 | `POST /app-api/mobile/openiita/getDeviceDetail` `{"deviceId"}` → `data.data.property.{名称: {value, occurred}}`，`state.online` |
| 下发指令 | `POST /app-api/mobile/openiita/setDeviceProperty` `{"deviceId", "items": "{\"WriteD\": \"<hex>\"}"}` |

## 控制 = 经云端转发的 Modbus RTU

`WriteD` 是一整帧 Modbus RTU：从站 `0x03`，CRC16/MODBUS 低字节在前。Wi-Fi 模块把它转给电机控制器，回包写进 `ResponseD` 属性（FC06 回寄存器地址，FC03 回字节数），并且会把解析出来的值更新到快照里。

| 寄存器 | 含义 | 快照属性 |
|---|---|---|
| `0x9D6C` | 电源，`0xAA` 开机、`0x55` 关机 | `MainSwitch`（170 / 85） |
| `0x9DD0` | 设定压力，单位 0.01 bar | `P`（单位 0.1 bar，比寄存器粗一级） |
| `0x9DD1` | 缺水压力，单位 0.01 bar | `EmtyRunP` |
| `0x9DD2` | 启动压力，单位 0.01 bar | `StartP`（单位 0.01 bar） |
| `0x9DD8`–`0x9DDA` | 温度保护和恢复阈值（高字节是保护值，低字节是恢复值），对应 IPM、水温、电机 | `*Protect` / `*Recover` |
| `0x9EED` | 实时上报时长，单位秒（小程序发 `0x78`） | — |

小程序打开设备页时会读取 `0x9D6C`×5 和 `0x9DD0`×0x20 这两块寄存器。写压力时，它用 FC10 一次写 `0x9DD0` 开始的 4 个寄存器（设定压力、缺水压力、启动压力、0）。集成改用 FC06 写单个寄存器，已经实测设备会确认。

## 关键行为

- **设备只在收到 `0x9EED` 之后的 120 秒内上报实时数据**，大约每 4～6 秒一次。不续期的话快照会一直停在旧值。协调器每 90 秒续一次（`LIVE_REPORT_RENEW`）。
- 设置类属性（电源、压力）只有设备回复读寄存器指令时才会刷新。所以协调器每 300 秒读一次（`SETTINGS_REFRESH`），每次写入后也会立刻读回。
- 回包有延迟，常常要等下一条指令下去才会到。写入后会把新值当作乐观值显示 120 秒，等快照里出现相同的值就清掉乐观值。
- 实时数据：`CurrentP` 实时压力，单位 0.01 bar；`Speed` 转速 rpm；`Powerlpf` 功率 W；`Iamax` 电流 A；`VDC` 电压；`WaterTemp`、`McTemp`、`IpmTemp` 是温度；`Err` 为 `"无"` 表示没有故障；`SwitchState[0]` 是流量开关（抓包里开水龙头后变成 "1"，比水泵启动早，属于推断，后两位含义未知）。
- 还没摸清的部分：自动/手动模式、手动挡位、童锁、转速控制。`RunMode`、`ManualModeNum`、`SpeedCtrl` 对应哪个寄存器还不知道，要再抓一次专门切换这些功能的包。

## 开发

- 测试：`uv venv /tmp/sofar_venv && uv pip install -p /tmp/sofar_venv pytest-homeassistant-custom-component`，然后执行 `/tmp/sofar_venv/bin/python -m pytest`。云端是假的（`tests/test_integration.py` 里的 `FakeApi`）。
- 部署：推送到 `myliyifei/hass-sofar` 的 main 分支，在 HA 的 Marketplace 里更新这个集成，然后重启 HA。
- 抓包文件（`*.har`）里有账号和 token，已经加进 `.gitignore`，不要提交。
