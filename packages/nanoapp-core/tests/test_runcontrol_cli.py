"""The command line keeps its own runner but shares the guard with the run control."""

from pathlib import Path


HERE = Path(__file__).resolve().parent


class Hold:
    released = 0

    def release(self):
        Hold.released += 1
