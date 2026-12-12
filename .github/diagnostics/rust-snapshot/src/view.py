# Host side. Only fixed-size RGB enters Tk. No guest strings, files or commands.
import os, sys, tkinter as tk
root = tk.Tk()
root.title('CaskPort | Isolated desktop | Close to discard')
root.resizable(False,False)
tk.Label(root,text='ISOLATED   •   Click for input   •   Close to discard this session',
         bg='#12354b',fg='white',pady=6).pack(fill='x')
blank = tk.PhotoImage(width=1280,height=720)
panel = tk.Label(root,width=1280,height=720,borderwidth=0,
                 image=blank)
panel.pack()
os.set_blocking(0,False)
os.set_blocking(1,False)
pressed = set()
def send(kind,x,y,code):
    try:
        os.write(1,f'{kind} {x} {y} {code}\n'.encode())
    except OSError:
        root.destroy()
def event(e):
    kind = int(e.type)
    if kind==4:
        panel.focus_force()
    if kind != 4 and panel.focus_get()!=panel:
        return
    code = e.keysym_num if kind in (2,3) else (0 if kind==6 else e.num)
    if kind in (2,4):
        pressed.add((kind+1,code))
    elif kind in (3,5):
        pressed.discard((kind,code))
    send(kind,max(0,min(e.x,1279)),max(0,min(e.y,719)),code)
def release(_):
    while pressed:
        kind,code = pressed.pop()
        send(kind,0,0,code)
for name in ('KeyPress','KeyRelease','ButtonPress','ButtonRelease','Motion'):
    panel.bind('<'+name+'>',event)
panel.bind('<FocusOut>',release)
frame = bytearray()
def poll():
    try:
        while len(frame)<2764800:
            part=os.read(0,2764800-len(frame))
            if not part:
                return root.destroy()
            frame.extend(part)
        panel.photo=tk.PhotoImage(data=b'P6\n1280 720\n255\n'+bytes(frame),format='PPM')
        panel.configure(image=panel.photo)
        frame.clear()
    except BlockingIOError:
        pass
    root.after(5,poll)
poll()
root.mainloop()
