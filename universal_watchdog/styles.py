"""Consistent visible borders, including Windows themes that ignore bordercolor."""
from tkinter import ttk

BORDER='#64748b'
ACTIVE_BORDER='#334155'


def configure_styles(root):
    style=ttk.Style(root)
    # Copy only the affected element layouts from clam. Keep the system theme
    # for the rest of the app; native Windows borders ignore colour options.
    theme=style.theme_use()
    style.theme_use('clam')
    layouts={name:style.layout(name) for name in ('TNotebook','TNotebook.Tab','TLabelframe','TEntry','TCombobox')}
    style.theme_use(theme)
    def clone(layout):
        output=[]
        for name,options in layout:
            element='Watchdog.'+name
            if element not in style.element_names():style.element_create(element,'from','clam',name)
            settings=dict(options)
            if 'children' in settings:settings['children']=clone(settings['children'])
            output.append((element,settings))
        return output
    for name,layout in layouts.items():
        custom='Watchdog.'+name
        style.layout(custom,clone(layout))
        style.configure(custom,borderwidth=2,bordercolor=BORDER,lightcolor=BORDER,darkcolor=BORDER)
    style.configure('Watchdog.TNotebook',tabmargins=(2,2,2,0),background='#f0f0f0')
    style.configure('Watchdog.TNotebook.Tab',padding=(9,5),background='#e2e8f0',foreground='#111827')
    style.map('Watchdog.TNotebook.Tab',background=[('selected','#ffffff'),('active','#f1f5f9')],bordercolor=[('selected',ACTIVE_BORDER),('!selected',BORDER)],lightcolor=[('selected',ACTIVE_BORDER),('!selected',BORDER)],darkcolor=[('selected',ACTIVE_BORDER),('!selected',BORDER)])
    style.configure('Watchdog.TLabelframe',relief='solid')
    for name in ('Watchdog.TEntry','Watchdog.TCombobox'):
        style.configure(name,padding=3)
        style.map(name,bordercolor=[('focus','#2563eb'),('!focus',BORDER)],lightcolor=[('focus','#2563eb'),('!focus',BORDER)],darkcolor=[('focus','#2563eb'),('!focus',BORDER)],fieldbackground=[('readonly','#f8fafc'),('!disabled','#ffffff')])
    return style
