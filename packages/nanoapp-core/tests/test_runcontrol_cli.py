"""The command line keeps its own runner but shares the guard with the run control."""


class Hold:
    released = 0

    def release(self):
        Hold.released += 1
