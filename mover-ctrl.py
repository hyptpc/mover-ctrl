#!/usr/bin/env python3

import argparse
import binascii
import math
import serial
import subprocess
import threading
import tempfile
import time
from pathlib import Path
import os

import alarm_list
import myenv

logger = myenv.get_logger('mover')

mover_device = '/dev/ttyUSB0'
device_id_list = {'x': 0, 'y': 1, 'z': 2}
position_deviation = 5
center = {'x': 0, 'y': 0, 'z': 0}
limit = {'x': (-400., 450.), 'y': 0, 'z': 0}

#______________________________________________________________________________
class MoverController():
  DEVICE_LIST = {'x': None, 'y': None, 'z': None}
  START_MAGIC = b'\xef'
  END_MAGIC = b'\x0d\x0a'
  # not for alarm but for moving status
  DEVIATION_LIST = {'x': None, 'y': None, 'z': None}
  SOUND_FILE = 'module/under_transition.wav'

  #____________________________________________________________________________
  def __init__(self, baudrate=115200, timeout=4.0):
    self.device_name = mover_device
    try:
      self.device = serial.Serial(self.device_name,
                                  parity=serial.PARITY_NONE,
                                  baudrate=baudrate,
                                  timeout=timeout)
      self.device.TERMINATOR = self.__class__.END_MAGIC
      logger.info(f'open serial device {self.device_name}')
      # logger.info(f'- parity = {serial.PARITY_NONE}')
      # logger.info(f'- baudrate = {baudrate}')
      # logger.info(f'- timeout = {timeout}')
    except serial.serialutil.SerialException:
      self.device = None
      logger.error(f'failed to open serial device {self.device_name}')
    for i in self.__class__.DEVICE_LIST.keys():
      val = device_id_list[i]
      if val is not None:
        self.__class__.DEVICE_LIST[i] = int(val)
      val = position_deviation
      self.__class__.DEVIATION_LIST[i] = int(val)
    self.mover_position_mon = dict()
    self.mover_position_set = dict()
    self.sound_file = self.__class__.SOUND_FILE
    self.thread_state = 'RUNNING'
    self.thread = threading.Thread(target=self.run_thread)
    self.thread.setDaemon(True)
    self.thread.start()

  #____________________________________________________________________________
  def __del__(self):
    # if self.servo_status(0x00) == 1:
    #   self.servo_off)
    if self.device is not None:
      self.device.close()

  #____________________________________________________________________________
  def __decode(self, line):
    try:
      linebytes = binascii.hexlify(line)
      response = linebytes[2:len(linebytes)-8] # except for start/end codes
      device_id = response[0:2]
      device_id = int(device_id, 16)
      # logger.info(f'{line} {linebytes} {response} {device_id}')
      cmd_no = response[2:4]
      cmd_no = int(cmd_no, 16)
      data = response[4:len(response)] # byte
      return device_id, cmd_no, data
    except ValueError:
      logger.error(f'communication error')
      # if self.sound_file is None:
      #   return
      # try:
      #   subprocess.Popen(['aplay', '-q', self.sound_file])
      # except FileNotFoundError:
      #   pass

  #____________________________________________________________________________
  def __get_bytes(self, device_id, cmd_no, data=None):
    device_id = device_id.to_bytes(1, 'big')
    cmd_no = cmd_no.to_bytes(1, 'big')
    ret = self.__class__.START_MAGIC + device_id + cmd_no
    if data is not None:
      ret += binascii.unhexlify(data)
    return ret + self.__get_crc(cmd_no, data) + self.__class__.END_MAGIC

  #____________________________________________________________________________
  def __get_crc(self, cmd_no, data=None):
    crc_data = cmd_no
    if data is not None:
      crc_data += binascii.unhexlify(data)
    ret_int = binascii.crc_hqx(crc_data, 0)
    ret = ret_int.to_bytes(2, 'big')
    return ret

  #____________________________________________________________________________
  def check_limit(self, axis):
    # rmon = 0
    # rset = 0
    # for key, val in self.__class__.DEVICE_LIST.items():
    #   if val is not None:
    #     vmon, vset = self.get_position(val)
    #     if key != 'z':
    #       rmon += (vmon - float(center[key]))**2
    #       rset += (vset - float(center[key]))**2
    # limit = xy_limit_r
    vmon, vset = self.get_position(axis)
    status =  (vmon > limit['x'][0] and limit['x'][1] > vmon and
               vset > limit['x'][0] and limit['x'][1] > vset)
    # status = True # (rmon < limit and rset < limit)
    # if not status:
    #   logger.error(f'rmon={math.sqrt(rmon):.1f}, ' +
    #                f'rset={math.sqrt(rset):.1f}, ' +
    #                f'limit={math.sqrt(limit):.1f}')
    return status

  #____________________________________________________________________________
  def device_info(self, device_id):
    device_id, cmd_no, data = self.send(device_id, 0x01)
    model = int(data.decode()) if data is not None else -1
    if model == 0x1:
      logger.info(f'ID = {device_id} device info: model = TSC')
    elif model == 0x2:
      logger.info(f'ID = {device_id} device info: model = TLC')
    elif model == 0x3:
      logger.info(f'ID = {device_id} device info: model = THC')
    elif model == 0x8:
      logger.info(f'ID = {device_id} device info: model = TSC-T')
    else:
      logger.error(f'ID = {device_id} device info: ' +
                     f'model = Unknown({model})')

  #____________________________________________________________________________
  def alarm_status(self, device_id):
    rdevice_id, cmd_no, data = self.send(device_id, 0x5b)
    if data is None or len(data) != 2:
      logger.error(f'ID = {device_id} ' +
                     'failed to read alarm status')
      return 0x100
    no = int(data, 16)
    no = 0x0 if no == 0xff else no
    if no != 0x0:
      logger.error(f'ID = {device_id} found alarm #{no}')
      for a in alarm_list.alarm_list:
        if no == a[0]:
          logger.error(a[2])
    return no

  #____________________________________________________________________________
  # def get_deviation(self, device_id):
  #   return self.get_parameter(device_id, 0x1e)

  #____________________________________________________________________________
  def get_manual_inching(self, device_id):
    return self.get_parameter(device_id, 0x1f)

  #____________________________________________________________________________
  def get_parameter(self, device_id, param_no):
    buf = str(param_no.to_bytes(2, 'little').hex())
    rdevice_id, cmd_no, data = self.send(device_id, 0x24, buf)
    if data is None or len(data) != 12:
      return 0
    no = int(data[:4], 16).to_bytes(2, 'little')
    no = int.from_bytes(no, 'big')
    val = int(data[4:], 16).to_bytes(4, 'little')
    val = int.from_bytes(val, 'big', signed=True)
    if param_no != no:
      logger.debug(f'ID = {device_id} ' +
                   f'invalid param#{no} returned: {val} ' +
                   f'({param_no}/{no})')
      return self.get_parameter(device_id, param_no)
    return val

  #____________________________________________________________________________
  def get_position(self, device_id):
    p = Path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "offset.txt"))
    offset = float(p.read_text().strip().split()[0])
    device_id, cmd_no, data = self.send(device_id, 0x17)
    if data is None or len(data) != 16:
      return -999999., -999999.
    vmon = int(data[:8], 16).to_bytes(4, 'little')
    vmon = int.from_bytes(vmon, 'big', signed=True)
    vset = int(data[8:], 16).to_bytes(4, 'little')
    vset = int.from_bytes(vset, 'big', signed=True)
    logger.debug(f'ID = {device_id} position: ' +
                 f'{int(data, 16):16x} ... {vmon:08x}  {vset:08x}')
    return vmon * 1e-4 - offset, vset * 1e-4 - offset

  #____________________________________________________________________________
  def get_speed(self, device_id):
    return self.get_parameter(device_id, 0x10)

  #____________________________________________________________________________
  def go_to(self, device_id, val):
    vmon, vset = self.get_position(device_id)
    if vmon == -999999. or vset == -999999:
      return False
    if val < limit['x'][0] or limit['x'][1] < val:
      logger.warning(f'value must be in {limit["x"]}')
      return False
    dist = val - vset
    self.set_manual_inching(device_id, int(dist*1000), False)
    if dist > 0:
      self.inching_up(device_id)
    else:
      self.inching_down(device_id)
    return True

  #____________________________________________________________________________
  def inching_down(self, device_id):
    ''' [um] '''
    device_id, cmd_no, data = self.send(device_id, 0x11, '02')
    status = 0x0 if data is None or len(data) != 2 else int(data, 16)
    if status == 0x1:
      return status
    else:
      logger.error(f'ID = {device_id} ' +
                     'failed to process inching down')
      return status

  #____________________________________________________________________________
  def inching_up(self, device_id):
    ''' [um] '''
    device_id, cmd_no, data = self.send(device_id, 0x11, '01')
    status = 0x0 if data is None or len(data) != 2 else int(data, 16)
    if status == 0x1:
      return status
    else:
      logger.error(f'ID = {device_id} ' +
                     'failed to process inching up')
      return status

  #____________________________________________________________________________
  def io_status(self, device_id):
    rdevice_id, rcmd_no, data = self.send(device_id, 0x19)
    if data is None or len(data) != 8:
      logger.error(f'ID = {device_id} failed to read I/O status')
      return None
    in_status = int(data[:4], 16).to_bytes(2, 'little')
    in_status = int.from_bytes(in_status, 'big')
    out_status = int(data[4:], 16).to_bytes(2, 'little')
    out_status = int.from_bytes(out_status, 'big')
    logger.debug(f'ID = {rdevice_id} io status: '
                 f'{in_status:04x} {out_status:04x}')
    move = (out_status >> 6) & 0x1
    svrdy = (out_status >> 13) & 0x1
    alm = (out_status >> 15) & 0x1
    logger.debug(f'ID = {rdevice_id} MOVE={move} ' +
                 f'SVRDY={svrdy} ALM={alm}')
    return out_status

  #____________________________________________________________________________
  def print_parameter(self, device_id):
    for key, val in self.__class__.DEVICE_LIST.items():
      if val == device_id:
        logger.info(f'ID = {device_id} param#-- deviation limit ' +
                           f'for status = ' +
                           f'{self.__class__.DEVIATION_LIST[key]} [um]')
    logger.info(f'ID = {device_id} param#01 area max = ' +
                       f'{self.get_parameter(device_id, 1)*1e-4} [mm]')
    logger.info(f'ID = {device_id} param#02 area min = ' +
                       f'{self.get_parameter(device_id, 2)*1e-4} [mm]')
    logger.info(f'ID = {device_id} param#03 soft max = ' +
                       f'{self.get_parameter(device_id, 3)*1e-4} [mm]')
    logger.info(f'ID = {device_id} param#04 soft min = ' +
                       f'{self.get_parameter(device_id, 4)*1e-4} [mm]')
    logger.info(f'ID = {device_id} param#06 zero offset = ' +
                       f'{self.get_parameter(device_id, 6)*1e-4} [mm]')
    logger.info(f'ID = {device_id} param#16 speed = ' +
                       f'{self.get_speed(device_id)} [mm]')
    logger.info(f'ID = {device_id} param#30 deviation limit for'
                       f' alarm = {self.get_parameter(device_id, 30)} [mm]')
    logger.info(f'ID = {device_id} param#31 inching = ' +
                       f'{self.get_manual_inching(device_id)*1e-3} [mm]')

  #____________________________________________________________________________
  def read_status(self, device_id):
    axis = device_id
    try:
      snap = dict()
      snap["servo"] = self.servo_status(axis)
      snap["alarm"] = self.alarm_status(axis)
      snap["limit"] = self.check_limit(axis)
      pos = self.get_position(axis)
      snap["pos-mon"] = pos[0]
      snap["pos-set"] = pos[1]
      snap["speed"] = self.get_speed(axis)
      io_status = self.io_status(axis)
      snap["move"] = (io_status >> 6) & 0x1
      # snap["svrdy"] = (io_status >> 13) & 0x1
      # snap["alm"] = (io_status >> 15) & 0x1
      snap["zero"] = self.zero_return_status(0)
      logger.info(f'{snap}')
    except Exception as e:
      logger.error("status read failed: %s", e)

  #____________________________________________________________________________
  def reset_alarm(self, device_id):
    device_id, cmd_no, data = self.send(device_id, 0x5c)
    no = -1 if data is None or len(data) == 0 else int(data, 16)
    if no == 0x1:
      time.sleep(0.2)
    else:
      logger.error(f'ID = {device_id} failed to reset alarm')

  #____________________________________________________________________________
  def run_thread(self):
    while self.thread_state == 'RUNNING':
      self.update()
      time.sleep(0.5)

  #____________________________________________________________________________
  def send(self, device_id, cmd_no, data=None):
    send = self.__get_bytes(device_id, cmd_no, data)
    vout = (f'ID: {device_id:2x}  CMD: {cmd_no:2x}  ' +
            f'DATA: {"--" if data is None else data}')
    logger.debug(f"ID = {device_id} W -->  " + vout)
    self.device.write(send)
    # time.sleep(0.1)
    ret = self.device.read_until(b'\r\n')
    if len(ret) == 0:
      logger.error(f'ID = {device_id} device timeout')
      return None, None, None
    rdevice_id, rcmd_no, rdata = self.__decode(ret)
    if rdevice_id != device_id or rcmd_no != cmd_no:
      logger.error(f'ID = {device_id} return invalid data  ' +
                          f'ID: {rdevice_id:2x}' +
                          f'  CMD: {rcmd_no:2x}' +
                          f'  DATA: {rdata.decode()}')
    logger.debug(f'ID = {device_id} R <--  ' +
                 f'ID: {rdevice_id:2x}' +
                 f'  CMD: {rcmd_no:2x}' +
                 f'  DATA: {rdata.decode()}')
    return rdevice_id, rcmd_no, rdata

  #____________________________________________________________________________
  def _save_position_offset(self, p, offset, saved_position):
    temporary = None
    try:
      with tempfile.NamedTemporaryFile(mode='w', dir=p.parent,
                                       prefix='.offset-', delete=False) as f:
        temporary = f.name
        f.write(f'{offset} {saved_position}\n')
      os.chmod(temporary, p.stat().st_mode & 0o777)
      os.replace(temporary, p)
    finally:
      if temporary is not None and os.path.exists(temporary):
        os.unlink(temporary)

  #____________________________________________________________________________
  def servo_off(self, device_id):
    servo = self.servo_status(device_id)
    if servo == 0:
      return
    if servo != 1:
      raise RuntimeError('Cannot turn servo off: unknown servo status')
    vmon, vset = self.get_position(device_id)
    if not math.isfinite(vmon) or vmon == -999999.:
      raise RuntimeError('Cannot turn servo off: position read failed')
    p = Path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "offset.txt"))
    offset = float(p.read_text().strip().split()[0])
    if not math.isfinite(offset):
      raise RuntimeError('Invalid position offset')
    logger.info(f'ID = {device_id} servo off')
    rdevice_id, cmd_no, data = self.send(device_id, 0x0c)
    status = 0x0 if data is None or len(data) != 2 else int(data, 16)
    if status == 0x1:
      self._save_position_offset(p, offset, vmon)
      time.sleep(0.5)
    else:
      logger.error(f'ID = {device_id} failed turn servo off')

  #____________________________________________________________________________
  def servo_on(self, device_id):
    servo = self.servo_status(device_id)
    if servo == 1:
      return
    if servo != 0:
      raise RuntimeError('Cannot turn servo on: unknown servo status')
    p = Path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "offset.txt"))
    vals = p.read_text().strip().split()
    old_offset, saved_position = float(vals[0]), float(vals[1])
    if not all(math.isfinite(v) for v in (old_offset, saved_position)):
      raise RuntimeError('Invalid position offset')
    logger.info(f'ID = {device_id} servo on')
    rdevice_id, cmd_no, data = self.send(device_id, 0x0b)
    status = 0x0 if data is None or len(data) != 2 else int(data, 16)
    if status == 0x1:
      time.sleep(0.5)
      vmon, vset = self.get_position(device_id)
      if not math.isfinite(vmon) or vmon == -999999.:
        raise RuntimeError('Servo is on but position read failed; offset unchanged')
      new_offset = vmon + old_offset - saved_position
      self._save_position_offset(p, new_offset, saved_position)
    else:
      logger.error(f'ID = {device_id} failed turn servo on')

  #____________________________________________________________________________
  def servo_status(self, device_id):
    rdevice_id, cmd_no, data = self.send(device_id, 0x15)
    status = 0x0 if data is None or len(data) != 2 else int(data, 16)
    if status == 0x0 or status == 0x1:
      return status
    else:
      logger.error(f'ID = {device_id} unknown servo ' +
                          f'status = {status}')
      return status

  #____________________________________________________________________________
  def set_manual(self, device_id):
    rdevice_id, rcmd_no, rdata = self.send(device_id, 0x70, '01')
    if rdata != b'01':
      logger.error(f'ID = {device_id} failed to set manual mode')
      return False
    logger.info(f'ID = {device_id} set_manual mode')
    return True

  #____________________________________________________________________________
  def set_manual_inching(self, device_id, inching, verbose=True):
    if verbose:
      logger.info(f'ID = {device_id} set manual inching: ' +
                         f'{inching/1000} [mm]')
    distance = abs(inching) # [um]
    self.set_parameter(device_id, 0x1f, distance)

  #____________________________________________________________________________
  def set_parameter(self, device_id, param_no, val):
    data = str((param_no.to_bytes(2, 'little') + val.to_bytes(4, 'little')).hex())
    rdevice_id, cmd_no, data = self.send(device_id, 0x25, data)
    status = int(data, 16) if data is not None and len(data) != 0 else 0x100
    if status != 0x1:
      logger.error(f'ID = {device_id} failed to set parameter' +
                          f'#{param_no}, val = {val}')

  #____________________________________________________________________________
  def set_speed(self, device_id, speed):
    logger.info(f'ID = {device_id} set speed: {speed} [mm/s]')
    ''' [mm/s] '''
    self.set_parameter(device_id, 0x10, abs(speed))

  #____________________________________________________________________________
  def stop(self, device_id):
    rdevice_id, cmd_no, data = self.send(device_id, 0x0f)
    status = 0x0 if data is None or len(data) != 2 else int(data, 16)
    if status == 0x1:
      return status
    else:
      logger.error(f'ID = {device_id} failed to stop moving')
      return status

  #____________________________________________________________________________
  def update(self):
    pass

  #____________________________________________________________________________
  def version(self, device_id):
    device_id, cmd_no, data = self.send(device_id, 0x04)
    if data is None or len(data) != 40:
      logger.error(f'ID = {device_id} failed to get version')
      return
    ver = int(data[:8], 16).to_bytes(4, 'big').decode()
    comment = int(data[8:], 16).to_bytes(16, 'big').decode()
    logger.info(f'ID = {device_id} ' +
                       f'version = {ver[0]}.{ver[1]}.{ver[2]}.{ver[3]}')
    logger.info(f'ID = {device_id} ' +
                       f'comment = {comment}')

  #____________________________________________________________________________
  def wait_until_reached(self, device_id):
    while True:
      out_status = self.io_status(device_id)
      move_bit = None
      if out_status is not None:
        move_bit = (out_status >> 6) & 0x1
      if move_bit != 1:
        return
      mover.read_status(0)
      time.sleep(1)

  #____________________________________________________________________________
  def zero_return(self, device_id):
    logger.info(f'ID = {device_id} zero return')
    self.send(device_id, 0x0d, '01')

  #____________________________________________________________________________
  def zero_return_status(self, device_id):
    device_id, cmd_no, data = self.send(device_id, 0x16)
    status = 0x100 if data is None or len(data) != 2 else int(data, 16)
    if status != 0x0 and status != 0x1 and status != 0x100:
      logger.error(f'ID = {device_id} ' +
                          f'unknown zero return status = {status}')
    return status

#______________________________________________________________________________
if __name__ == '__main__':
  p = argparse.ArgumentParser(description='Mover Controller')
  sub = p.add_subparsers(dest="cmd", metavar="{status,servo,speed,goto,reset,zero}")
  sp_status = sub.add_parser("status", help="Print status")
  sp_servo = sub.add_parser("servo", help="Servo on/off")
  sp_servo.add_argument("value", type=int)
  sp_speed = sub.add_parser("speed", help="Set Speed")
  sp_speed.add_argument("value", type=int)
  sp_goto = sub.add_parser("goto", help="Go to")
  sp_goto.add_argument("value", type=float)
  sp_reset = sub.add_parser("reset", help="Reset alarm")
  sp_zero = sub.add_parser("zero", help="Zero return")
  args = p.parse_args()

  mover = MoverController()

  if args.cmd in (None, "status"):
    pass

  if args.cmd == "servo":
    try:
      if args.value == 0:
        mover.servo_off(0)
      elif args.value == 1:
        mover.servo_on(0)
    except Exception as e:
      logger.error(e)

  if args.cmd == "speed":
    try:
      mover.set_speed(0, args.value)
    except Exception as e:
      logger.error(e)

  if args.cmd == "goto":
    try:
      mover.go_to(0, args.value)
      mover.wait_until_reached(0)
    except Exception as e:
      logger.error(e)

  if args.cmd == "reset":
    try:
      mover.reset_alarm(0)
    except Exception as e:
      logger.error(e)

  if args.cmd == "zero":
    try:
      mover.zero_return(0)
      mover.wait_until_reached(0)
    except Exception as e:
      logger.error(e)

  mover.read_status(0)
