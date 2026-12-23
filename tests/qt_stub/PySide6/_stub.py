# Stub PySide6 "đủ dùng" để chạy kiểm thử không cần Qt thật (QThread.start() chạy đồng bộ).
import itertools
class _Noop:
    def __init__(s,*a,**k): pass
    def __call__(s,*a,**k): return _Noop()
    def __getattr__(s,n): return _Noop()
    def __bool__(s): return True
    def __iter__(s): return iter(())
    def __or__(s,o): return s
    def __int__(s): return 0
class _Enum:
    def __init__(s,n="E"): s.n=n
    def __or__(s,o): return s
    def __and__(s,o): return s
    def __int__(s): return 256 if s.n=="UserRole" else 1000+abs(hash(s.n))%1000
    def __add__(s,o): return int(s)+int(o)
    __radd__=__add__
    def __bool__(s): return True
    def __eq__(s,o): return isinstance(o,_Enum) and o.n==s.n
    def __hash__(s): return hash(s.n)
class _NS:
    def __init__(s,n=""): s._n=n
    def __getattr__(s,n):
        if n[:1].isupper(): return _NS(n) if n in ("ItemDataRole","AlignmentFlag","Orientation","StandardButton","StateFlag","TextElideMode","ShortcutContext","ItemFlag","ContextMenuPolicy","MediaStatus","OpenModeFlag","DialogCode","SelectionBehavior","SelectionMode","EditTrigger","Key","KeyboardModifier","CursorShape","GlobalColor","ScrollHint","CoordinateMode","StandardKey","CheckState","WindowType") else _Enum(n)
        return _Noop()
class Signal:
    def __init__(s,*t): pass
    def __set_name__(s,o,n): s.n=n
    def __get__(s,o,t=None):
        if o is None: return s
        d=o.__dict__.setdefault("_sig",{})
        return d.setdefault(s.n,_Bound())
class _Bound:
    def __init__(s): s.cbs=[]; s.log=[]; s.blocked=False
    def connect(s,f,*a): s.cbs.append(f)
    def disconnect(s,*a): s.cbs=[]
    def emit(s,*a):
        s.log.append(a)
        for f in list(s.cbs): f(*a)
class QObject:
    def __init__(s,parent=None): s._blocked=False
    def blockSignals(s,b): old=s._blocked; s._blocked=b; return old
    def deleteLater(s): pass
class QThread(QObject):
    finished=Signal()
    def start(s): s.run()
    def isRunning(s): return False
    def wait(s,*a): return True
    def terminate(s): pass
    def quit(s): pass
class QTimer(QObject):
    timeout=Signal()
    singles=[]
    def __init__(s,*a): super().__init__(); s.active=False
    def start(s,ms=0): s.active=True
    def stop(s): s.active=False
    @staticmethod
    def singleShot(ms,fn): QTimer.singles.append(fn)
class QWidget(QObject):
    def __init__(s,*a,**k): super().__init__(); s._lay=None; s._vis=True; s._enabled=True; s._tip=""
    def setLayout(s,l): s._lay=l
    def layout(s): return s._lay or _Noop()
    def setEnabled(s,b): s._enabled=b
    def isEnabled(s): return s._enabled
    def __getattr__(s,n):
        if n.startswith("__"): raise AttributeError(n)
        return _Noop()
class QApplication(QWidget):
    @staticmethod
    def instance(): return None
class _Layout(QWidget): pass
class QLabel(QWidget):
    def __init__(s,t="",*a): super().__init__(); s._t=t
    def setText(s,t): s._t=t
    def text(s): return s._t
class QPushButton(QLabel):
    clicked=Signal()
class QCheckBox(QLabel):
    toggled=Signal(bool); stateChanged=Signal(int)
    def __init__(s,*a): super().__init__(*a); s._c=False
    def isChecked(s): return s._c
    def setChecked(s,b): s._c=bool(b)
class QLineEdit(QLabel):
    editingFinished=Signal(); textChanged=Signal(str)
class QProgressBar(QWidget):
    def __init__(s,*a): super().__init__(); s._v=0
    def setValue(s,v): s._v=v
    def value(s): return s._v
class QSlider(QWidget):
    valueChanged=Signal(int); sliderReleased=Signal(); sliderPressed=Signal()
    def __init__(s,*a): super().__init__(); s._v=0; s._r=(0,100)
    def setRange(s,a,b): s._r=(a,b)
    def setMinimum(s,a): pass
    def setMaximum(s,a): pass
    def value(s): return s._v
    def setValue(s,v):
        v=max(s._r[0],min(s._r[1],int(v)))
        if v!=s._v:
            s._v=v
            if not s._blocked: s.valueChanged.emit(v)
class QDoubleSpinBox(QWidget):
    valueChanged=Signal(float); editingFinished=Signal()
    def __init__(s,*a): super().__init__(); s._v=0.0
    def setRange(s,a,b): s._r=(a,b)
    def value(s): return s._v
    def setValue(s,v):
        if v!=s._v:
            s._v=float(v)
            if not s._blocked: s.valueChanged.emit(s._v)
class QComboBox(QWidget):
    currentIndexChanged=Signal(int); currentTextChanged=Signal(str); activated=Signal(int)
    def __init__(s,*a): super().__init__(); s._items=[]; s._i=-1; s._roles={}
    def addItem(s,t,d=None): s._items.append([t,d]); (s._i==-1) and s._set(0)
    def addItems(s,l):
        for t in l: s.addItem(t)
    def clear(s): s._items=[]; s._roles={}; s._i=-1
    def count(s): return len(s._items)
    def _set(s,i):
        s._i=i
        if not s._blocked:
            s.currentIndexChanged.emit(i); s.currentTextChanged.emit(s.currentText())
    def setCurrentIndex(s,i):
        if i!=s._i and 0<=i<len(s._items): s._set(i)
    def currentIndex(s): return s._i
    def currentText(s): return s._items[s._i][0] if 0<=s._i<len(s._items) else ""
    def setCurrentText(s,t):
        for i,(x,_) in enumerate(s._items):
            if x==t: s.setCurrentIndex(i); return
    def findText(s,t):
        for i,(x,_) in enumerate(s._items):
            if x==t: return i
        return -1
    def itemData(s,i,role=None):
        if role is not None and int(role)!=256: return s._roles.get((i,int(role)))
        return s._items[i][1] if 0<=i<len(s._items) else None
    def setItemData(s,i,v,role=256): 
        if int(role)==256: s._items[i][1]=v
        else: s._roles[(i,int(role))]=v
    def currentData(s,role=256): return s.itemData(s._i,role)
    def itemText(s,i): return s._items[i][0]
class QTableWidgetItem:
    def __init__(s,t=""): s._t=t; s._d={}; s.bg=None; s.fg=None; s.tip=""; s._row=-1; s._col=-1
    def text(s): return s._t
    def setText(s,t): s._t=t
    def setBackground(s,b): s.bg=b
    def setForeground(s,b): s.fg=b
    def setToolTip(s,t): s.tip=t
    def setData(s,r,v): s._d[int(r)]=v
    def data(s,r): return s._d.get(int(r))
    def row(s): return s._row
    def column(s): return s._col
    def __getattr__(s,n):
        if n.startswith("__"): raise AttributeError(n)
        return _Noop()
class _Idx:
    def __init__(s,r,c): s._r=r; s._c=c
    def row(s): return s._r
    def column(s): return s._c
class QTableWidget(QWidget):
    itemSelectionChanged=Signal(); itemDoubleClicked=Signal(object); customContextMenuRequested=Signal(object); cellChanged=Signal(int,int)
    def __init__(s,*a): super().__init__(); s._rows=0; s._cols=0; s._items={}; s._sel=[]; s._hidden=set()
    def setColumnCount(s,n): s._cols=n
    def columnCount(s): return s._cols
    def setRowCount(s,n):
        s._rows=n; s._items={k:v for k,v in s._items.items() if k[0]<n}
    def rowCount(s): return s._rows
    def setItem(s,r,c,it): it._row,it._col=r,c; s._items[(r,c)]=it
    def item(s,r,c): return s._items.get((r,c))
    def selectedIndexes(s): return [_Idx(r,0) for r in s._sel]
    def select_rows(s,rows): s._sel=sorted(rows); s.itemSelectionChanged.emit()
    def clearSelection(s): s._sel=[]
    def clearContents(s): s._items={}
    def setColumnHidden(s,c,h): s._hidden.add(c) if h else s._hidden.discard(c)
    def isColumnHidden(s,c): return c in s._hidden
    def selectRow(s,r): s._sel=[r]
    def blockSignals(s,b): old=s._blocked; s._blocked=b; return old
class _Msg:
    Yes=_Enum("Yes"); No=_Enum("No"); Cancel=_Enum("Cancel"); Save=_Enum("Save"); Discard=_Enum("Discard"); Ok=_Enum("Ok")
    answer=None; log=[]
    @classmethod
    def _r(cls,kind,*a,**k):
        cls.log.append((kind,a[1:3] if len(a)>2 else a))
        return cls.answer if cls.answer is not None else cls.Yes
class QMessageBox(QWidget):
    Yes=_Msg.Yes; No=_Msg.No; Cancel=_Msg.Cancel; Save=_Msg.Save; Discard=_Msg.Discard; Ok=_Msg.Ok
    StandardButton=_NS("StandardButton")
    @staticmethod
    def question(*a,**k): return _Msg._r("question",*a)
    @staticmethod
    def warning(*a,**k): return _Msg._r("warning",*a)
    @staticmethod
    def information(*a,**k): return _Msg._r("information",*a)
    @staticmethod
    def critical(*a,**k): return _Msg._r("critical",*a)
class QFileDialog(QWidget):
    nxt={"open":("",""),"dir":"","save":("","")}
    @staticmethod
    def getOpenFileName(*a,**k): return QFileDialog.nxt["open"]
    @staticmethod
    def getExistingDirectory(*a,**k): return QFileDialog.nxt["dir"]
    @staticmethod
    def getSaveFileName(*a,**k): return QFileDialog.nxt["save"]
class QInputDialog(QWidget):
    nxt=("",False)
    @staticmethod
    def getText(*a,**k): return QInputDialog.nxt
    @staticmethod
    def getItem(*a,**k): return QInputDialog.nxt
    @staticmethod
    def getMultiLineText(*a,**k): return QInputDialog.nxt
class QAction(QObject):
    triggered=Signal(bool)
    def __init__(s,t="",parent=None): super().__init__(); s._t=t; s._en=True
    def setEnabled(s,b): s._en=b
    def isEnabled(s): return s._en
    def setText(s,t): s._t=t
    def text(s): return s._t
    def __getattr__(s,n):
        if n.startswith("__"): raise AttributeError(n)
        return _Noop()
class QMenu(QWidget):
    def __init__(s,*a): super().__init__(); s.actions=[]
    def addAction(s,a,fn=None):
        if isinstance(a,str): a=QAction(a); fn and a.triggered.connect(lambda *_,f=fn:f())
        s.actions.append(a); return a
    def addMenu(s,m): return m
    def addSeparator(s): pass
    def clear(s): s.actions=[]
    def exec(s,*a): return None
class QMenuBar(QWidget):
    def addMenu(s,m): return m
class QDialog(QWidget):
    DialogCode=_NS("DialogCode")
class QDialogButtonBox(QWidget):
    StandardButton=_NS("StandardButton")
class QColor:
    def __init__(s,*a): s.a=a
    def name(s): return "#%02x%02x%02x"%tuple(s.a[:3]) if len(s.a)>=3 and all(isinstance(x,int) for x in s.a[:3]) else "#808080"
    def lighter(s,*a): return s
    def darker(s,*a): return s
    def __getattr__(s,n):
        if n.startswith("__"): raise AttributeError(n)
        return _Noop()
class QKeySequence:
    Open=_Enum("Open"); Undo=_Enum("Undo"); Redo=_Enum("Redo"); New=_Enum("New"); SelectAll=_Enum("SelectAll")
    def __init__(s,*a): pass
class QBuffer(QObject):
    def __getattr__(s,n):
        if n.startswith('__'): raise AttributeError(n)
        return _Noop()
class QByteArray:
    def __init__(s,b=b""): s.b=b
class QUrl:
    def __init__(s,*a): pass
class QIODevice: OpenModeFlag=_NS("OpenModeFlag")
class QAudioOutput(QObject):
    def __init__(s,*a): super().__init__(); s.vol=1
    def setVolume(s,v): s.vol=v
class QMediaPlayer(QObject):
    mediaStatusChanged=Signal(object); errorOccurred=Signal(object,str)
    MediaStatus=_NS("MediaStatus")
    def __init__(s,*a): super().__init__(); s.played=[]; s.stopped=0
    def setAudioOutput(s,o): pass
    def setSourceDevice(s,*a): s._src=a
    def setSource(s,u): s._src=u
    def play(s): s.played.append(1)
    def stop(s): s.stopped+=1
for _n in ("QGroupBox","QHBoxLayout","QVBoxLayout","QFormLayout","QGridLayout","QSpinBox","QStyle","QStyledItemDelegate","QDesktopServices","QItemSelectionModel","QPen","QLinearGradient","QGradient","QBrush"):
    globals()[_n]=type(_n,(QWidget,),{})
class _QDS(QWidget):
    opened=[]
    @staticmethod
    def openUrl(u): _QDS.opened.append(u)
QDesktopServices=_QDS
QItemSelectionModel=type("QItemSelectionModel",(QWidget,),{"SelectionFlag":_NS("SelectionFlag")})
QStyle=type("QStyle",(QWidget,),{"StateFlag":_NS("StateFlag")})
QGradient=type("QGradient",(QWidget,),{"CoordinateMode":_NS("CoordinateMode")})
QUrl.fromLocalFile=staticmethod(lambda p: ("file",p))
_Noop.__and__=lambda s,o: s
_Noop.__rand__=lambda s,o: s
_Noop.__invert__=lambda s: s
_Enum.__invert__=lambda s: s
_Enum.__rand__=lambda s,o: s
QApplication.setOverrideCursor=staticmethod(lambda *a: None)
QApplication.restoreOverrideCursor=staticmethod(lambda *a: None)
QTableWidget.EditTrigger=_NS("EditTrigger"); QTableWidget.SelectionBehavior=_NS("SelectionBehavior"); QTableWidget.SelectionMode=_NS("SelectionMode")
QKeySequence.StandardKey=_NS("StandardKey")
for _n in ("QSize","QRect","QFont","QPainter","QIcon","QPixmap"):
    globals().setdefault(_n,type(_n,(QWidget,),{}))
def _findData(s,d):
    for i,(t,x) in enumerate(s._items):
        if x==d: return i
    return -1
QComboBox.findData=_findData
class QSpinBox(QWidget):
    valueChanged=Signal(int)
    def __init__(s,*a): super().__init__(); s._v=0
    def value(s): return s._v
    def setValue(s,v): s._v=int(v)
globals()["QSpinBox"]=QSpinBox
