"""Música original del vídeo vertical (piano, cuerdas y pizzicato). Tiempos en segundos, atados a la voz.
Instrumentos: FluidR3 GM (licencia MIT). Necesita mido, fluidsynth y ffmpeg."""
import random, subprocess, sys
import mido
random.seed(4)
N = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
n = lambda s: 12 * (int(s[-1]) + 1) + N[s[0]] + s.count("#")
notas = []
def pon(c, s, t, d, v): notas.append((c, n(s), max(0, t + random.uniform(-.008, .008)), d, int(v + random.uniform(-3, 3))))
P, CU, BA, PZ = 0, 1, 2, 3
def arp(t, nn, v, paso=.35, largo=1.0):
    for i, s in enumerate(nn.split()):
        if s != "-": pon(P, s, t + i * paso, largo, v + (7 if i % 4 == 0 else 0))
def cu(t, vv, d, v):
    for s in vv.split(): pon(CU, s, t, d, v)
# La foto, hoy
pon(P, "B2", 0, 2.3, 50); pon(P, "F#4", 0, 2.3, 56); pon(P, "D5", .8, 1.5, 50); pon(P, "C#5", 1.6, .8, 46)
# 1961
arp(2.45, "G2 D3 B3 D4 G4 D4 B3 D4 G4", 56); cu(2.45, "B3 D4 G4", 3.2, 44)
for t, s in [(2.8, "B4"), (3.5, "D5"), (4.2, "G5"), (4.9, "F#5")]: pon(P, s, t, .9, 62)
# Hoy, casi nadie
pon(P, "E2", 5.78, 1.8, 50); pon(P, "B4", 5.95, .6, 52); pon(P, "G4", 6.25, .6, 48); pon(P, "E4", 6.55, 1.0, 44)
# El árbol crece: un compás cada 2,8 s
B = 2.8
comp = [(7.8, "D3 A3 D4 F#4 A4 F#4 D4 A3", "D4 F#4 A4", "D2"), (7.8 + B, "C#3 A3 C#4 E4 A4 E4 C#4 A3", "C#4 E4 A4", "A1"),
        (7.8 + 2 * B, "B2 F#3 B3 D4 F#4 D4 B3 F#3", "B3 D4 F#4", "B1"), (7.8 + 3 * B, "G2 D3 G3 B3 D4 B3 G3 D3", "B3 D4 G4", "G1"),
        (7.8 + 4 * B, "A2 E3 A3 C#4 E4 - - -", "C#4 E4 A4", "A1")]
for i, (t, a, v, b) in enumerate(comp):
    arp(t, a, 54 + i); cu(t, v, B + .1, 40 + 4 * min(i, 2)); pon(BA, b, t, B, 50)
    if 0 < i < 4:
        for k in range(8): pon(PZ, v.split()[k % 3], t + k * .35, .2, 44)
for t, s, d in [(7.8, "A5", 1.4), (9.2, "F#5", .7), (9.9, "G5", .7), (10.6, "A5", .7), (11.3, "B5", .7), (12.0, "C#6", 1.4), (13.4, "D6", 1.4), (14.8, "B5", .7), (15.5, "A5", .7), (16.2, "G5", 1.4), (17.6, "B5", 1.4), (19.0, "A5", 1.4), (20.4, "E5", 1.6)]:
    pon(P, s, t, d, 63)
# ¿Quién es? Tres notas y silencio desde 24,4
pon(P, "B2", 22.25, 1.6, 46); pon(P, "F#4", 22.25, 1.6, 52); pon(P, "D5", 23.0, .9, 48); pon(P, "C#5", 23.75, .5, 44)
# Dalva: vuelve todo en mayor
for i, s in enumerate("D2 A2 D3 F#3 A3 D4 F#4 A4 D5".split()): pon(P, s, 26.06 + i * .012, 2.4, 74)
F = [(26.06, "D3 A3 D4 F#4 A4 F#4 D4 A3", "D4 F#4 A4", "D2"), (28.86, "G2 D3 G3 B3 D4 B3 G3 D3", "B3 D4 G4", "G1"), (31.66, "A2 E3 A3 C#4 - - - -", "C#4 E4 A4", "A1")]
for t, a, v, b in F: arp(t, a, 62); cu(t, v, 2.9 if t < 31 else 1.5, 60); pon(BA, b, t, 2.8 if t < 31 else 1.4, 58)
for t, s, d in [(26.8, "D6", .7), (27.5, "A5", 1.3), (28.86, "B5", 1.0), (29.9, "D6", 1.0), (30.6, "C#6", .9), (31.66, "E6", 1.3)]: pon(P, s, t, d, 72)
for i, s in enumerate("D2 A2 D3 F#3 A3 D4 F#4 D5 F#5".split()): pon(P, s, 33.06 + i * .05, 3.6, 64)
cu(33.06, "D3 A3 D4 F#4", 3.3, 54)
T = 480; sg = lambda t: int(t * T * 2)  # 120 pulsos por minuto: 1 s = 960
ev = []
for c, prog, vol, pan in [(P, 0, 112, 60), (CU, 48, 66, 74), (BA, 42, 58, 54), (PZ, 45, 70, 84)]:
    ev += [(0, 0, mido.Message("program_change", channel=c, program=prog)), (0, 0, mido.Message("control_change", channel=c, control=7, value=vol)),
           (0, 0, mido.Message("control_change", channel=c, control=10, value=pan)), (0, 0, mido.Message("control_change", channel=c, control=91, value=60))]
for c, k, t, d, v in notas:
    ev += [(sg(t), 2, mido.Message("note_on", channel=c, note=k, velocity=max(1, min(127, v)))), (sg(t + d), 1, mido.Message("note_off", channel=c, note=k))]
mid = mido.MidiFile(ticks_per_beat=T); p = mido.MidiTrack(); mid.tracks.append(p); a = 0
for t, _, m in sorted(ev, key=lambda e: (e[0], e[1])): m.time = t - a; a = t; p.append(m)
import tempfile; T = tempfile.mkdtemp()
mid.save(T+"/m.mid"); sal = sys.argv[1]
subprocess.run(["fluidsynth", "-ni", "-g", "0.7", "-r", "48000", "-o", "synth.reverb.room-size=0.6", "-o", "synth.reverb.level=0.4", "-F", T+"/m-crudo.wav", "/usr/share/sounds/sf2/FluidR3_GM.sf2", T+"/m.mid"], check=True, stdout=subprocess.DEVNULL)
# Silencio de verdad entre 24,55 y 26,0
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", T+"/m-crudo.wav", "-af",
    "highpass=f=35,volume='if(lt(t,24.4),1,if(lt(t,24.75),(24.75-t)/0.35,if(lt(t,26.0),0,1)))':eval=frame,afade=t=out:st=35.3:d=1.5,atrim=0:36.8,apad=whole_dur=36.8", "-ar", "48000", sal], check=True)
