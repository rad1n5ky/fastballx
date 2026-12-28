"""An Xbox style controller seen from the front: our own vector drawing, without a logo. `python pad.py` draws pad.png
with Chrome or Edge (only needed after a change here; the picture is in the repository)."""
import os
import re
import subprocess
import tempfile
def svg():
    half="M505,60 L345,60 C300,34 215,36 176,74 C118,102 92,160 66,245 C30,360 -2,490 8,580 C16,645 64,672 112,652 C168,628 214,548 268,490 C294,462 322,452 362,452 L505,452"
    def mir(p): return re.sub(r'(-?\d+),(-?\d+)',lambda m:f'{1010-int(m[1])},{m[2]}',p)
    L=half+' Z'; R=mir(half)+' Z'
    trig="M196,72 C196,20 226,2 262,2 C300,2 322,22 330,64 Z"; bump="M170,80 C196,34 268,18 340,38 C372,48 404,54 440,58 L440,74 L180,90 Z"
    def stick(x,y): return f'''<circle cx="{x}" cy="{y}" r="72" fill="url(#dish)"/><circle cx="{x}" cy="{y}" r="60" fill="#17191c"/><circle cx="{x}" cy="{y}" r="57" fill="url(#cap)"/><circle cx="{x}" cy="{y}" r="41" fill="url(#cup)" stroke="#0c0d0f" stroke-width="3"/>'''
    def face(x,y,l,c): return f'''<circle cx="{x}" cy="{y}" r="34" fill="#9da3ad" opacity=".55"/><circle cx="{x}" cy="{y}" r="31" fill="url(#btn)"/><circle cx="{x}" cy="{y}" r="30" fill="none" stroke="#4a4e55" stroke-width="2"/><text x="{x}" y="{y+14.5}" text-anchor="middle" font-family="Bahnschrift" font-weight="600" font-size="41" fill="{c}">{l}</text>'''
    def small(x,y,g): return f'<circle cx="{x}" cy="{y}" r="22" fill="#a6abb5" opacity=".6"/><circle cx="{x}" cy="{y}" r="19.5" fill="#f3f4f7" stroke="#8b909a" stroke-width="2"/>'+g
    menu=''.join(f'<path d="M572,{y} h18" stroke="#3b3f46" stroke-width="3.2" stroke-linecap="round"/>' for y in(198,205,212))
    view='<rect x="425.500" y="195.500" width="13" height="11" rx="2" fill="none" stroke="#3b3f46" stroke-width="2.800"/><rect x="420.500" y="202.500" width="13" height="11" rx="2" fill="#f3f4f7" stroke="#3b3f46" stroke-width="2.800"/>'
    dx,dy=365,337; w,l=17,52
    cross=f'M{dx-w},{dy-l} h{2*w} v{l-w} h{l-w} v{2*w} h-{l-w} v{l-w} h-{2*w} v-{l-w} h-{l-w} v-{2*w} h{l-w} Z'
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1010 668" width="2020" height="1336"><defs>
<linearGradient id="body" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f7f8fb"/><stop offset=".45" stop-color="#e6e8ef"/><stop offset="1" stop-color="#cfd2dc"/></linearGradient>
<linearGradient id="edgeL" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#8e93a3" stop-opacity=".55"/><stop offset=".1" stop-color="#8e93a3" stop-opacity="0"/><stop offset=".9" stop-color="#8e93a3" stop-opacity="0"/><stop offset="1" stop-color="#8e93a3" stop-opacity=".55"/></linearGradient>
<linearGradient id="dark" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#4b4f57"/><stop offset="1" stop-color="#1d1f23"/></linearGradient>
<linearGradient id="bump" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#5c6069"/><stop offset=".6" stop-color="#2b2e33"/><stop offset="1" stop-color="#1d1f23"/></linearGradient>
<radialGradient id="dish"><stop offset=".8" stop-color="#7f8592"/><stop offset="1" stop-color="#d9dce4"/></radialGradient>
<radialGradient id="cap" cx=".5" cy=".35"><stop offset="0" stop-color="#4a4e56"/><stop offset="1" stop-color="#25282c"/></radialGradient>
<radialGradient id="cup" cx=".5" cy=".7"><stop offset="0" stop-color="#454951"/><stop offset="1" stop-color="#26292e"/></radialGradient>
<radialGradient id="btn" cx=".5" cy=".3"><stop offset="0" stop-color="#3a3d43"/><stop offset="1" stop-color="#141518"/></radialGradient>
<radialGradient id="disk" cx=".5" cy=".35"><stop offset="0" stop-color="#d9dce4"/><stop offset="1" stop-color="#aeb3bf"/></radialGradient>
<filter id="b" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="9"/></filter>
<clipPath id="all"><path d="{L}"/><path d="{R}"/></clipPath></defs>
<path d="{trig}" fill="url(#dark)"/><path d="{mir(trig)}" fill="url(#dark)"/>
<path d="{bump}" fill="url(#bump)"/><path d="{mir(bump).replace('L570,74','L570,74')}" fill="url(#bump)"/><rect x="430" y="50" width="150" height="30" rx="8" fill="#2b2e33"/>
<path d="{L}" fill="url(#body)"/><path d="{R}" fill="url(#body)"/><rect x="495" y="60" width="20" height="392" fill="url(#body)" opacity="0"/>
<g clip-path="url(#all)"><rect x="0" y="0" width="1010" height="668" fill="url(#edgeL)"/>
<path d="M112,652 C168,628 214,548 268,490 C294,462 322,452 362,452 L648,452 C688,452 716,462 742,490 C796,548 842,628 898,652" fill="none" stroke="#6d7282" stroke-width="22" opacity=".5" filter="url(#b)"/>
<path d="M176,74 C215,36 300,34 345,60 L665,60 C710,34 795,36 834,74" fill="none" stroke="#fff" stroke-width="9" opacity=".95" filter="url(#b)"/>
<path d="M345,60 C362,112 420,150 505,150 C590,150 648,112 665,60 Z" fill="#fff" opacity=".45"/></g>
<circle cx="505" cy="112" r="38" fill="#a6abb5" opacity=".6"/><circle cx="505" cy="112" r="34" fill="#f6f7fa" stroke="#9096a1" stroke-width="2.500"/><circle cx="505" cy="112" r="21" fill="none" stroke="#c3c7d0" stroke-width="4"/>
{small(430,205,view)}{small(580,205,menu)}<rect x="488" y="238" width="34" height="18" rx="9" fill="#f3f4f7" stroke="#8b909a" stroke-width="2"/>
{stick(225,205)}{stick(645,337)}
<circle cx="{dx}" cy="{dy}" r="70" fill="#c3c7d1"/><circle cx="{dx}" cy="{dy}" r="66" fill="url(#disk)"/><path d="{cross}" fill="#2a2d32" stroke="#15171a" stroke-width="3" stroke-linejoin="round"/><circle cx="{dx}" cy="{dy}" r="13" fill="#1d1f23"/>
{face(785,267,'A','#6cc24a')}{face(847,205,'B','#e84848')}{face(723,205,'X','#4096e8')}{face(785,143,'Y','#f6c42e')}
</svg>'''
def render(out):
    h=os.path.join(tempfile.gettempdir(),'pad.html'); open(h,'w').write('<style>*{margin:0;background:transparent}svg{display:block}</style>'+svg())
    for exe in('C:/Program Files/Google/Chrome/Application/chrome.exe','C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'):
        if os.path.exists(exe):
            subprocess.run([exe,'--headless=new','--disable-gpu','--default-background-color=00000000','--window-size=2020,1336','--hide-scrollbars','--user-data-dir='+os.path.join(tempfile.gettempdir(),'pad-chrome'),'--screenshot='+os.path.abspath(out),'file:///'+h.replace('\\','/')],check=True,capture_output=True,timeout=60); return
if __name__=='__main__': render('pad.png')
