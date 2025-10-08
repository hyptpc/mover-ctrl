import logging
import rich

def get_logger(name: str = "default", level=logging.INFO) -> logging.Logger:
  logger = logging.getLogger(name)
  if not logger.handlers:
    from rich.logging import RichHandler
    handler = RichHandler(
      rich_tracebacks=True,
      markup=True,
      show_time=True,
      show_path=False,
    )
    formatter = logging.Formatter("%(message)s")
    # handler = logging.StreamHandler()
    # formatter = logging.Formatter(
    #   '(%(name)s) [%(levelname)s] %(message)s',
    #   # datefmt="%Y-%m-%d %H:%M:%S"
    # )
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    logger.setLevel(level)
    logger.propagate = False
  return logger
