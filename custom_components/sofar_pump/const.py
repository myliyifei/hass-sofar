DOMAIN = "sofar_pump"

BASE_URL = "https://prd-factory.openiita.com"

CONF_SCAN_INTERVAL = "scan_interval"
DEFAULT_SCAN_INTERVAL = 30
MIN_SCAN_INTERVAL = 10
MAX_SCAN_INTERVAL = 600

# The pump only pushes live readings for a while after a "live report" command
# (register 0x9EED = seconds). Renew before it runs out.
LIVE_REPORT_SECONDS = 120
LIVE_REPORT_RENEW = 90

# Settings (switch, pressures) are only refreshed in the cloud when the pump
# answers a register read, so read them back periodically.
SETTINGS_REFRESH = 300

# Modbus RTU tunnelled through the cloud property "WriteD".
SLAVE_ID = 0x03
REG_MAIN_SWITCH = 0x9D6C      # 0xAA on, 0x55 off
REG_SET_PRESSURE = 0x9DD0     # 0.01 bar
REG_START_PRESSURE = 0x9DD2   # 0.01 bar
REG_LIVE_REPORT = 0x9EED
SWITCH_ON = 0xAA
SWITCH_OFF = 0x55

# Register blocks the app reads when opening the device page.
READ_BLOCKS = ((0x9D6C, 0x05), (0x9DD0, 0x20))
