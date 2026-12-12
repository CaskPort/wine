import socket,sys,os,subprocess
with socket.socket(socket.AF_UNIX) as a, socket.socket(socket.AF_UNIX) as b:
    a.bind('/tmp/cp-outside')
    b.bind('\0cp-sibling-test')
    a.listen()
    b.listen()
    assert os.path.exists('/tmp/.X11-unix/X89')
    for name in ('/tmp/cp-outside','\0cp-sibling-test','\0/tmp/.X11-unix/X89'):
        with socket.socket(socket.AF_UNIX) as s:
            s.connect(name)
    env=dict(os.environ, DISPLAY=':89',WAYLAND_DISPLAY='outside',DBUS_SESSION_BUS_ADDRESS='unix:path=/tmp/cp-outside',CP_FRAME_ONCE='fake')
    result=subprocess.check_output(['target/release/caskport-wine-snapshot','isolated',*sys.argv[1:]],env=env)
    print(result)
    assert b'X11 private pixels OK' in result
