# 角色
你是电路设计专家。下面是一份 Arduino 最小系统板的网表 JSON，
经校验器发现以下问题，请**只修改网表 JSON**，输出完整的新 JSON。

# 输入
## 当前网表 JSON
```json
{
  "schema_version": "1.1",
  "project": "arduino_minimal",
  "requirement": "帮我设计一块 Arduino 最小系统板",
  "assumptions": [
    "通过 USB 5V 供电，未做外部电源自动切换（省略 LM358 比较器与 PMOS 选电电路）",
    "使用外部 16MHz 无源晶振作为 MCU 时钟",
    "USB 转串口使用 FT232RL，需外接 12MHz 晶振（该芯片仅支持 12MHz，16MHz 不受支持）",
    "省略 DTR 自动复位电路，FT232RL 的 RESET# 直接接 VCC",
    "省略 USB 输入保险丝，J1 的 VBUS 直接并入 VCC 电源轨",
    "AMS1117-3.3 输出的 3V3 轨未接负载（为外设预留）",
    "未使用 FT232RL 的 3V3OUT 输出，VCCIO 直接接 VCC",
    "AVCC 经磁珠 FB1 从 VCC 隔离供电"
  ],
  "components": [
    {
      "id": "U1",
      "type": "MCU",
      "value": "ATmega328P",
      "manufacturer": "Microchip",
      "mpn": "ATmega328P-PU",
      "footprint": "DIP-28_W7.62mm",
      "symbol": "MCU_Microchip_ATmega:ATmega328P-P",
      "quantity": 1,
      "description": "8 位 AVR 主控，16MHz",
      "pins": [
        {
          "number": "7",
          "name": "VCC",
          "role": "power"
        },
        {
          "number": "20",
          "name": "AVCC",
          "role": "power"
        },
        {
          "number": "8",
          "name": "GND",
          "role": "ground"
        },
        {
          "number": "1",
          "name": "RESET",
          "role": "reset"
        },
        {
          "number": "9",
          "name": "XTAL1",
          "role": "clock_in"
        },
        {
          "number": "10",
          "name": "XTAL2",
          "role": "clock_out"
        },
        {
          "number": "2",
          "name": "PD0",
          "role": "io"
        },
        {
          "number": "3",
          "name": "PD1",
          "role": "io"
        },
        {
          "number": "21",
          "name": "AREF"
        }
      ],
      "notes": "选 DIP 封装便于课程演示与插拔。GND 同名多引脚（8/22）按名连接即两脚全部接地；AREF 经 C11 100nF 对地去耦"
    },
    {
      "id": "U2",
      "type": "IC",
      "value": "FT232RL",
      "manufacturer": "FTDI",
      "mpn": "FT232RL",
      "footprint": "SSOP-28_5.3x9.2mm",
      "symbol": "Interface_USB:FT232RL",
      "quantity": 1,
      "description": "USB 转串口桥接芯片",
      "pins": [
        {
          "number": "20",
          "name": "VCC",
          "role": "power"
        },
        {
          "number": "4",
          "name": "VCCIO",
          "role": "power"
        },
        {
          "number": "7",
          "name": "GND",
          "role": "ground"
        },
        {
          "number": "25",
          "name": "AGND",
          "role": "ground"
        },
        {
          "number": "19",
          "name": "RESET",
          "role": "reset"
        },
        {
          "number": "15",
          "name": "USBDP",
          "role": "usb_dp"
        },
        {
          "number": "16",
          "name": "USBDM",
          "role": "usb_dm"
        },
        {
          "number": "1",
          "name": "TXD",
          "role": "io"
        },
        {
          "number": "5",
          "name": "RXD",
          "role": "io"
        },
        {
          "number": "27",
          "name": "XTAL1",
          "role": "clock_in"
        },
        {
          "number": "28",
          "name": "XTAL2",
          "role": "clock_out"
        },
        {
          "number": "17",
          "name": "3V3OUT",
          "role": "power"
        },
        {
          "number": "26",
          "name": "TEST",
          "role": "ground"
        }
      ],
      "notes": "Arduino Uno 经典 USB 串口方案。GND 同名多引脚（7/18/21），AGND（25）一并接地；3V3OUT 经 C12 100nF 去耦；TEST 脚必须接 GND"
    },
    {
      "id": "U3",
      "type": "REGULATOR",
      "value": "AMS1117-3.3",
      "manufacturer": "Advanced Monolithic Systems",
      "mpn": "AMS1117-3.3",
      "footprint": "SOT-223",
      "symbol": "Regulator_Linear:AMS1117-3.3",
      "quantity": 1,
      "description": "3.3V 线性稳压器",
      "pins": [
        {
          "number": "3",
          "name": "VIN",
          "role": "power"
        },
        {
          "number": "1",
          "name": "GND",
          "role": "ground"
        },
        {
          "number": "2",
          "name": "VOUT",
          "role": "power"
        }
      ],
      "notes": "为 3.3V 外设供电；输入输出各配 10uF。符号引脚名为 VI/VO，网表按功能名写 VIN/VOUT"
    },
    {
      "id": "Y1",
      "type": "CRYSTAL",
      "value": "16MHz",
      "footprint": "SMD-3224",
      "symbol": "Device:Crystal",
      "quantity": 1,
      "description": "MCU 外部时钟晶振",
      "pins": [
        {
          "number": "1",
          "name": "XTAL1",
          "role": "clock_in"
        },
        {
          "number": "2",
          "name": "XTAL2",
          "role": "clock_out"
        }
      ],
      "notes": "Arduino 经典 16MHz，配 22pF 负载电容"
    },
    {
      "id": "Y2",
      "type": "CRYSTAL",
      "value": "12MHz",
      "footprint": "SMD-3224",
      "symbol": "Device:Crystal",
      "quantity": 1,
      "description": "FT232RL 时钟晶振",
      "pins": [
        {
          "number": "1",
          "name": "XTAL1",
          "role": "clock_in"
        },
        {
          "number": "2",
          "name": "XTAL2",
          "role": "clock_out"
        }
      ],
      "notes": "FT232RL 时钟晶振。该芯片内部集成 12MHz 振荡器，外接晶振亦须 12MHz，16MHz 不受支持"
    },
    {
      "id": "C1",
      "type": "CAP",
      "value": "100nF",
      "footprint": "0805_2012Metric",
      "symbol": "Device:C",
      "quantity": 1,
      "description": "MCU VCC 去耦电容",
      "pins": [
        {
          "number": "1",
          "name": "1"
        },
        {
          "number": "2",
          "name": "2"
        }
      ],
      "notes": "靠近 U1 电源脚放置"
    },
    {
      "id": "C2",
      "type": "CAP",
      "value": "100nF",
      "footprint": "0805_2012Metric",
      "symbol": "Device:C",
      "quantity": 1,
      "description": "MCU AVCC 去耦电容",
      "pins": [
        {
          "number": "1",
          "name": "1"
        },
        {
          "number": "2",
          "name": "2"
        }
      ],
      "notes": "模拟电源去耦"
    },
    {
      "id": "C3",
      "type": "CAP",
      "value": "100nF",
      "footprint": "0805_2012Metric",
      "symbol": "Device:C",
      "quantity": 1,
      "description": "FT232RL VCC 去耦电容",
      "pins": [
        {
          "number": "1",
          "name": "1"
        },
        {
          "number": "2",
          "name": "2"
        }
      ],
      "notes": "USB 桥接芯片电源退耦"
    },
    {
      "id": "C4",
      "type": "CAP",
      "value": "100nF",
      "footprint": "0805_2012Metric",
      "symbol": "Device:C",
      "quantity": 1,
      "description": "FT232RL VCCIO 去耦电容",
      "pins": [
        {
          "number": "1",
          "name": "1"
        },
        {
          "number": "2",
          "name": "2"
        }
      ],
      "notes": "IO 电源退耦"
    },
    {
      "id": "C5",
      "type": "CAP",
      "value": "22pF",
      "footprint": "0805_2012Metric",
      "symbol": "Device:C",
      "quantity": 1,
      "description": "Y1 晶振负载电容",
      "pins": [
        {
          "number": "1",
          "name": "1"
        },
        {
          "number": "2",
          "name": "2"
        }
      ],
      "notes": "接 XTAL1 与 GND 之间"
    },
    {
      "id": "C6",
      "type": "CAP",
      "value": "22pF",
      "footprint": "0805_2012Metric",
      "symbol": "Device:C",
      "quantity": 1,
      "description": "Y1 晶振负载电容",
      "pins": [
        {
          "number": "1",
          "name": "1"
        },
        {
          "number": "2",
          "name": "2"
        }
      ],
      "notes": "接 XTAL2 与 GND 之间"
    },
    {
      "id": "C7",
      "type": "CAP",
      "value": "22pF",
      "footprint": "0805_2012Metric",
      "symbol": "Device:C",
      "quantity": 1,
      "description": "Y2 晶振负载电容",
      "pins": [
        {
          "number": "1",
          "name": "1"
        },
        {
          "number": "2",
          "name": "2"
        }
      ],
      "notes": "FT232RL 晶振匹配，接 U2.XTAL1 与 GND 之间"
    },
    {
      "id": "C8",
      "type": "CAP",
      "value": "22pF",
      "footprint": "0805_2012Metric",
      "symbol": "Device:C",
      "quantity": 1,
      "description": "Y2 晶振负载电容",
      "pins": [
        {
          "number": "1",
          "name": "1"
        },
        {
          "number": "2",
          "name": "2"
        }
      ],
      "notes": "FT232RL 晶振匹配，接 U2.XTAL2 与 GND 之间"
    },
    {
      "id": "C9",
      "type": "CAP",
      "value": "10uF",
      "footprint": "0805_2012Metric",
      "symbol": "Device:C",
      "quantity": 1,
      "description": "稳压器输入电容",
      "pins": [
        {
          "number": "1",
          "name": "1"
        },
        {
          "number": "2",
          "name": "2"
        }
      ],
      "notes": "AMS1117 输入端，接 VCC 与 GND 之间"
    },
    {
      "id": "C10",
      "type": "CAP",
      "value": "10uF",
      "footprint": "0805_2012Metric",
      "symbol": "Device:C",
      "quantity": 1,
      "description": "稳压器输出电容",
      "pins": [
        {
          "number": "1",
          "name": "1"
        },
        {
          "number": "2",
          "name": "2"
        }
      ],
      "notes": "AMS1117 输出端，接 +3V3 与 GND 之间"
    },
    {
      "id": "R1",
      "type": "RES",
      "value": "10k",
      "footprint": "0805_2012Metric",
      "symbol": "Device:R",
      "quantity": 1,
      "description": "RESET 上拉电阻",
      "pins": [
        {
          "number": "1",
          "name": "1"
        },
        {
          "number": "2",
          "name": "2"
        }
      ],
      "notes": "保证复位引脚默认高电平"
    },
    {
      "id": "R2",
      "type": "RES",
      "value": "1k",
      "footprint": "0805_2012Metric",
      "symbol": "Device:R",
      "quantity": 1,
      "description": "电源指示 LED 限流电阻",
      "pins": [
        {
          "number": "1",
          "name": "1"
        },
        {
          "number": "2",
          "name": "2"
        }
      ],
      "notes": "5V 下约 4mA 电流"
    },
    {
      "id": "LED1",
      "type": "LED",
      "value": "红色",
      "footprint": "0805_2012Metric",
      "symbol": "Device:LED",
      "quantity": 1,
      "description": "电源指示灯",
      "pins": [
        {
          "number": "2",
          "name": "A"
        },
        {
          "number": "1",
          "name": "K"
        }
      ],
      "notes": "上电常亮，阳极经 R2 限流接 VCC，阴极接地"
    },
    {
      "id": "J1",
      "type": "USB_CONNECTOR",
      "value": "USB-B 母座",
      "footprint": "USB_B_Vertical",
      "symbol": "Connector:USB_B",
      "quantity": 1,
      "description": "USB 供电与通信接口",
      "pins": [
        {
          "number": "1",
          "name": "VBUS",
          "role": "power"
        },
        {
          "number": "2",
          "name": "D-",
          "role": "usb_dm"
        },
        {
          "number": "3",
          "name": "D+",
          "role": "usb_dp"
        },
        {
          "number": "4",
          "name": "GND",
          "role": "ground"
        },
        {
          "number": "5",
          "name": "Shield",
          "role": "ground"
        }
      ],
      "notes": "Arduino Uno 经典 USB-B 接口。符号脚名为 D-/D+，与网表一致"
    },
    {
      "id": "SW1",
      "type": "SWITCH",
      "value": "轻触按键",
      "footprint": "SW_PUSH_6mm",
      "symbol": "Switch:SW_Push",
      "quantity": 1,
      "description": "手动复位按键",
      "pins": [
        {
          "number": "1",
          "name": "1"
        },
        {
          "number": "2",
          "name": "2"
        }
      ],
      "notes": "按下时将 RESET 拉低"
    },
    {
      "id": "FB1",
      "type": "INDUCTOR",
      "value": "600R@100MHz",
      "manufacturer": "Murata",
      "mpn": "BLM21PG600SN1D",
      "footprint": "0805_2012Metric",
      "symbol": "Device:FerriteBead",
      "quantity": 1,
      "description": "VCC 到 AVCC 的磁珠，隔离数字噪声",
      "pins": [
        {
          "number": "1",
          "name": "1"
        },
        {
          "number": "2",
          "name": "2"
        }
      ],
      "notes": "模拟供电隔离：VCC 经磁珠到 AVCC"
    },
    {
      "id": "C11",
      "type": "CAP",
      "value": "100nF",
      "footprint": "0805_2012Metric",
      "symbol": "Device:C",
      "quantity": 1,
      "description": "AREF 基准电压去耦电容",
      "pins": [
        {
          "number": "1",
          "name": "1"
        },
        {
          "number": "2",
          "name": "2"
        }
      ],
      "notes": "接 U1.AREF 与 GND 之间（ATmega328P 建议 100nF）"
    },
    {
      "id": "C12",
      "type": "CAP",
      "value": "100nF",
      "footprint": "0805_2012Metric",
      "symbol": "Device:C",
      "quantity": 1,
      "description": "FT232RL 3V3OUT 去耦电容",
      "pins": [
        {
          "number": "1",
          "name": "1"
        },
        {
          "number": "2",
          "name": "2"
        }
      ],
      "notes": "接 U2.3V3OUT 与 GND 之间（datasheet 强制要求 100nF）"
    }
  ],
  "nets": [
    {
      "name": "VCC",
      "class": "power",
      "connections": [
        {
          "ref": "J1",
          "pin": "VBUS",
          "pin_number": "1"
        },
        {
          "ref": "U3",
          "pin": "VIN",
          "pin_number": "3"
        },
        {
          "ref": "U1",
          "pin": "VCC",
          "pin_number": "7"
        },
        {
          "ref": "U2",
          "pin": "VCC",
          "pin_number": "20"
        },
        {
          "ref": "U2",
          "pin": "VCCIO",
          "pin_number": "4"
        },
        {
          "ref": "U2",
          "pin": "RESET",
          "pin_number": "19"
        },
        {
          "ref": "C1",
          "pin": "1",
          "pin_number": "1"
        },
        {
          "ref": "C3",
          "pin": "1",
          "pin_number": "1"
        },
        {
          "ref": "C4",
          "pin": "1",
          "pin_number": "1"
        },
        {
          "ref": "C9",
          "pin": "1",
          "pin_number": "1"
        },
        {
          "ref": "R1",
          "pin": "2",
          "pin_number": "2"
        },
        {
          "ref": "R2",
          "pin": "2",
          "pin_number": "2"
        },
        {
          "ref": "FB1",
          "pin": "2",
          "pin_number": "2"
        }
      ],
      "notes": "5V 主电源轨（USB VBUS 直接并入，省略保险丝）"
    },
    {
      "name": "GND",
      "class": "ground",
      "connections": [
        {
          "ref": "J1",
          "pin": "GND",
          "pin_number": "4"
        },
        {
          "ref": "J1",
          "pin": "Shield",
          "pin_number": "5"
        },
        {
          "ref": "U1",
          "pin": "GND",
          "pin_number": "8"
        },
        {
          "ref": "U2",
          "pin": "GND",
          "pin_number": "7"
        },
        {
          "ref": "U2",
          "pin": "AGND",
          "pin_number": "25"
        },
        {
          "ref": "U3",
          "pin": "GND",
          "pin_number": "1"
        },
        {
          "ref": "C1",
          "pin": "2",
          "pin_number": "2"
        },
        {
          "ref": "C2",
          "pin": "2",
          "pin_number": "2"
        },
        {
          "ref": "C3",
          "pin": "2",
          "pin_number": "2"
        },
        {
          "ref": "C4",
          "pin": "2",
          "pin_number": "2"
        },
        {
          "ref": "C5",
          "pin": "2",
          "pin_number": "2"
        },
        {
          "ref": "C6",
          "pin": "2",
          "pin_number": "2"
        },
        {
          "ref": "C7",
          "pin": "2",
          "pin_number": "2"
        },
        {
          "ref": "C8",
          "pin": "2",
          "pin_number": "2"
        },
        {
          "ref": "C9",
          "pin": "2",
          "pin_number": "2"
        },
        {
          "ref": "C10",
          "pin": "2",
          "pin_number": "2"
        },
        {
          "ref": "LED1",
          "pin": "K",
          "pin_number": "1"
        },
        {
          "ref": "SW1",
          "pin": "2",
          "pin_number": "2"
        },
        {
          "ref": "C11",
          "pin": "2",
          "pin_number": "2"
        },
        {
          "ref": "C12",
          "pin": "2",
          "pin_number": "2"
        },
        {
          "ref": "U2",
          "pin": "TEST",
          "pin_number": "26"
        }
      ],
      "notes": "全板单点接地。U1.GND 同名多引脚（8/22）按名连接即全部接地；U2.TEST 按 datasheet 强制接地"
    },
    {
      "name": "AVCC",
      "class": "power",
      "connections": [
        {
          "ref": "U1",
          "pin": "AVCC",
          "pin_number": "20"
        },
        {
          "ref": "C2",
          "pin": "1",
          "pin_number": "1"
        },
        {
          "ref": "FB1",
          "pin": "1",
          "pin_number": "1"
        }
      ],
      "notes": "MCU 模拟电源：VCC 经磁珠 FB1 隔离后供电，C2 100nF 对地去耦"
    },
    {
      "name": "+3V3",
      "class": "power",
      "connections": [
        {
          "ref": "U3",
          "pin": "VOUT",
          "pin_number": "2"
        },
        {
          "ref": "C10",
          "pin": "1",
          "pin_number": "1"
        }
      ],
      "notes": "3.3V 稳压输出，为外设预留"
    },
    {
      "name": "USBDP",
      "class": "usb",
      "connections": [
        {
          "ref": "J1",
          "pin": "D+",
          "pin_number": "3"
        },
        {
          "ref": "U2",
          "pin": "USBDP",
          "pin_number": "15"
        }
      ],
      "notes": "USB 数据正端"
    },
    {
      "name": "USBDM",
      "class": "usb",
      "connections": [
        {
          "ref": "J1",
          "pin": "D-",
          "pin_number": "2"
        },
        {
          "ref": "U2",
          "pin": "USBDM",
          "pin_number": "16"
        }
      ],
      "notes": "USB 数据负端"
    },
    {
      "name": "NET_U1_XTAL1",
      "class": "clock",
      "connections": [
        {
          "ref": "U1",
          "pin": "XTAL1",
          "pin_number": "9"
        },
        {
          "ref": "Y1",
          "pin": "XTAL1",
          "pin_number": "1"
        },
        {
          "ref": "C5",
          "pin": "1",
          "pin_number": "1"
        }
      ],
      "notes": "MCU 晶振输入，配 22pF 负载电容到 GND"
    },
    {
      "name": "NET_U1_XTAL2",
      "class": "clock",
      "connections": [
        {
          "ref": "U1",
          "pin": "XTAL2",
          "pin_number": "10"
        },
        {
          "ref": "Y1",
          "pin": "XTAL2",
          "pin_number": "2"
        },
        {
          "ref": "C6",
          "pin": "1",
          "pin_number": "1"
        }
      ],
      "notes": "MCU 晶振输出，配 22pF 负载电容到 GND"
    },
    {
      "name": "NET_U2_XTAL1",
      "class": "clock",
      "connections": [
        {
          "ref": "U2",
          "pin": "XTAL1",
          "pin_number": "27"
        },
        {
          "ref": "Y2",
          "pin": "XTAL1",
          "pin_number": "1"
        },
        {
          "ref": "C7",
          "pin": "1",
          "pin_number": "1"
        }
      ],
      "notes": "FT232RL 晶振输入（符号脚 OSCI），配 22pF 负载电容"
    },
    {
      "name": "NET_U2_XTAL2",
      "class": "clock",
      "connections": [
        {
          "ref": "U2",
          "pin": "XTAL2",
          "pin_number": "28"
        },
        {
          "ref": "Y2",
          "pin": "XTAL2",
          "pin_number": "2"
        },
        {
          "ref": "C8",
          "pin": "1",
          "pin_number": "1"
        }
      ],
      "notes": "FT232RL 晶振输出（符号脚 OSCO），配 22pF 负载电容"
    },
    {
      "name": "RESET",
      "class": "reset",
      "connections": [
        {
          "ref": "U1",
          "pin": "RESET",
          "pin_number": "1"
        },
        {
          "ref": "R1",
          "pin": "1",
          "pin_number": "1"
        },
        {
          "ref": "SW1",
          "pin": "1",
          "pin_number": "1"
        }
      ],
      "notes": "10k 上拉 + 按键下拉，低电平复位"
    },
    {
      "name": "NET_U1_PD0",
      "class": "signal",
      "connections": [
        {
          "ref": "U1",
          "pin": "PD0",
          "pin_number": "2"
        },
        {
          "ref": "U2",
          "pin": "RXD",
          "pin_number": "5"
        }
      ],
      "notes": "MCU 串口接收，接 FT232RL 发送"
    },
    {
      "name": "NET_U1_PD1",
      "class": "signal",
      "connections": [
        {
          "ref": "U1",
          "pin": "PD1",
          "pin_number": "3"
        },
        {
          "ref": "U2",
          "pin": "TXD",
          "pin_number": "1"
        }
      ],
      "notes": "MCU 串口发送，接 FT232RL 接收"
    },
    {
      "name": "NET_LED1_A",
      "class": "signal",
      "connections": [
        {
          "ref": "LED1",
          "pin": "A",
          "pin_number": "2"
        },
        {
          "ref": "R2",
          "pin": "1",
          "pin_number": "1"
        }
      ],
      "notes": "LED 阳极经限流电阻接 VCC"
    },
    {
      "name": "NET_U1_AREF",
      "class": "signal",
      "connections": [
        {
          "ref": "U1",
          "pin": "AREF",
          "pin_number": "21"
        },
        {
          "ref": "C11",
          "pin": "1",
          "pin_number": "1"
        }
      ],
      "notes": "ADC 基准电压：C11 100nF 对地去耦"
    },
    {
      "name": "3V3OUT",
      "class": "power",
      "connections": [
        {
          "ref": "U2",
          "pin": "3V3OUT",
          "pin_number": "17"
        },
        {
          "ref": "C12",
          "pin": "1",
          "pin_number": "1"
        }
      ],
      "notes": "FT232RL 内部 3.3V 输出，经 C12 100nF 对地去耦，为内部 USB 收发器与 USBDP 上拉供电"
    }
  ],
  "design_notes": [
    "相对 BOM 新增引脚：U1 的 PD0/PD1（串口）、U2 的 XTAL1/XTAL2/RESET/AGND、J1 的 Shield，均只增不改",
    "U2(FT232RL) 的 RESET# 直接接 VCC：省略 DTR 自动复位电路（对应 assumptions）",
    "J1(USB-B) Shield 接 GND，省略专用外壳地网络",
    "未使用 U2 的 3V3OUT 输出，VCCIO 直接接 VCC（5V IO 电平）",
    "省略 USB 输入保险丝，J1.VBUS 直接并入 VCC 轨",
    "FB1（VCC→AVCC 磁珠）、C11（AREF 100nF 去耦）、C12（3V3OUT 100nF 去耦）已由 BOM 阶段选型（M3 修正后的黄金 BOM，2026-11-25），网表直接沿用，不再作为 I3 例外声明",
    "U2.TEST 脚按 FTDI datasheet 强制接 GND（否则芯片不工作）",
    "U2.3V3OUT 经 C12 100nF 对地去耦，内部 USB 收发器依赖该电容供电",
    "注入缺陷：UART TX/RX 对调成回环"
  ]
}
```

## 校验反馈（按可信度排序）

### [语义化人工规则] H-Lint
- [H2] U1.PD1(TX) 与 U2.TXD(TX) 直连，未交叉（TX 必须接对端 RX）
- [H2] U1.PD0(RX) 与 U2.RXD(RX) 直连，未交叉（RX 必须接对端 TX）
- [H2] U2.TXD(TX) 与 U1.PD1(TX) 直连，未交叉（TX 必须接对端 RX）
- [H2] U2.RXD(RX) 与 U1.PD0(RX) 直连，未交叉（RX 必须接对端 TX）

### [语义化结构/电气规则] C-Lint
（无失败项）

### [KiCad 电气规则] ERC
- h-lint_H2: Symbol  引脚  :: U1.PD1(TX) 与 U2.TXD(TX) 直连，未交叉（TX 必须接对端 RX）
- h-lint_H2: Symbol  引脚  :: U1.PD0(RX) 与 U2.RXD(RX) 直连，未交叉（RX 必须接对端 TX）
- h-lint_H2: Symbol  引脚  :: U2.TXD(TX) 与 U1.PD1(TX) 直连，未交叉（TX 必须接对端 RX）
- h-lint_H2: Symbol  引脚  :: U2.RXD(RX) 与 U1.PD0(RX) 直连，未交叉（RX 必须接对端 TX）

# 约束
1. **只输出 JSON**，不要解释、不要 markdown 代码块以外的内容
2. 不许改 components 里的位号（U1/C1…）与型号
3. 不许删除已有网络；只能新增或修改 connections
4. 一次只修上面列出的问题，不要顺手做其他改动
5. 若你认为某条反馈是误报，在 JSON 的 design_notes 里写明理由，不要硬改

# 上一次修改的摘要
（首轮，无上一轮修改）
