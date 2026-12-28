import socket
connect = socket.socket.connect
connect_ex = socket.socket.connect_ex
def blocked_connect(self, address):
    if self.family in (socket.AF_INET, socket.AF_INET6):
        raise AssertionError("Conexão de rede bloqueada durante teste offline")
    return connect(self, address)
def blocked_connect_ex(self, address):
    if self.family in (socket.AF_INET, socket.AF_INET6):
        raise AssertionError("Conexão de rede bloqueada durante teste offline")
    return connect_ex(self, address)
socket.socket.connect = blocked_connect
socket.socket.connect_ex = blocked_connect_ex
