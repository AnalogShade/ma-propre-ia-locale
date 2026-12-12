"""Canal Windows local, une page mémoire par réplique, aucun serveur réseau."""
import mmap,json,struct,time
SIZE=4096
def channel(name):
    return mmap.mmap(-1,SIZE,tagname=name)
def publish(mailbox,state,pose=None):
    data=json.dumps([state,pose],ensure_ascii=False).encode('utf8')
    if len(data)>SIZE-16:raise ValueError('Message trop long')
    seq=struct.unpack_from('<I',mailbox,0)[0]
    struct.pack_into('<I',mailbox,0,seq+1)
    mailbox[8:8+len(data)]=data
    struct.pack_into('<I',mailbox,4,len(data))
    struct.pack_into('<I',mailbox,0,seq+2)
def read(mailbox):
    seq,n=struct.unpack_from('<II',mailbox)
    if not seq or seq%2 or n>SIZE-16:return None
    data=mailbox[8:8+n]
    if seq!=struct.unpack_from('<I',mailbox)[0]:return None
    return json.loads(data)
def cancel(mailbox):
    mailbox[SIZE-1]=1
def heartbeat(mailbox):
    struct.pack_into('<d',mailbox,SIZE-16,time.monotonic())
def stopped(mailbox):
    return mailbox[SIZE-1]!=0 or time.monotonic()-struct.unpack_from('<d',mailbox,SIZE-16)[0]>3

