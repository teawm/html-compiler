import sys


def main():
    try:
        from gui_app import App
        app = App()
        app.run()
    except Exception as exc:
        message = f"Критическая ошибка при запуске приложения:\n{exc}"

        try:
            import tkinter as tk
            from tkinter import messagebox

            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("Критическая ошибка", message)
            root.destroy()
        except Exception:
            print(message, file=sys.stderr)

        sys.exit(1)


if __name__ == "__main__":
    main()