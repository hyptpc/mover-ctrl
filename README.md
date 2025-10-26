mover-ctrl
##########

A Python CLI to operate a serially connected mover controller.

## Commands (CLI)

```sh
./mover-ctrl.py {status|servo|speed|goto|reset|zero} [value]
# with no subcommand, it behaves like 'status' (and always prints final status once).
```

- status: print current status

```sh
./mover-ctrl.py status
```

- servo: 0=OFF, 1=ON

```sh
./mover-ctrl.py servo 1 # ON
./mover-ctrl.py servo 0 # OFF
```

- speed: set speed in mm/s

```sh
./mover-ctrl.py speed 5
```

- goto: move to position in mm

```sh
./mover-ctrl.py goto 100.0
```

- reset: reset alarm

```sh
./mover-ctrl.py reset
```

- zero: zero calibration

```sh
./mover-ctrl.py zero
```

## Typical Output

```sh
(mover) [INFO] {'servo': 1, 'alarm': 0, 'limit': True, 'pos-mon': 12.345, 'pos-set': 12.345, 'speed': 5, 'move': 0, 'zero': 1}
```
