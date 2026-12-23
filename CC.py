#!/usr/bin/env python
# coding: utf-8

"""Complete Column — application entry point."""

import matplotlib
matplotlib.use("TkAgg")

from cc_library.ui.app import MainApp


if __name__ == "__main__":
    app = MainApp()
    app.mainloop()
