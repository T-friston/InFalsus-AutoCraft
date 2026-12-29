import os
import tkinter as tk

from craft.studio import Studio


def main():
    if os.name == "nt":
        import ctypes

        ctypes.windll.user32.SetProcessDPIAware()
    root = tk.Tk()
    root.tk.call("tk", "scaling", 1.33)
    Studio(root)
    root.mainloop()


if __name__ == "__main__":
    main()
