"""Compone la música del vídeo (piano y cuerdas, 80 pulsos por minuto).

Pieza original para Raízes. Los instrumentos son muestras de FluidR3 GM (licencia MIT).
    python herramientas/musica.py      necesita: pip install mido, fluidsynth y ffmpeg
"""
import random, subprocess
from pathlib import Path
import mido

RAIZ = Path(__file__).resolve().parent.parent
T = 480
random.seed(7)
notas = []  # canal, nota, inicio en pulsos, duración, fuerza

N = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
def n(s):
    return 12 * (int(s[-1]) + 1) + N[s[0]] + s.count("#")
def pon(canal, s, t, d, v):
    notas.append((canal, n(s), max(0, t + random.uniform(-.012, .012)), d, int(v + random.uniform(-3, 3))))
def arpegio(compas, pulsos, v, paso=.5, largo=1.6):
    for i, s in enumerate(pulsos):
        if s: pon(0, s, compas * 4 + i * paso, largo, v + (6 if i == 0 else 0))
def melodia(compas, frase, v):
    for t, s, d in frase: pon(0, s, compas * 4 + t, d, v)
def cuerdas(compas, voces, v, largo=4.15):
    for s in voces: pon(1, s, compas * 4, largo, v)
def bajo(compas, s, v, largo=4.05):
    pon(2, s, compas * 4, largo, v)

# 1-3 · la foto: casi nada, en menor
arpegio(0, ["B2", None, "F#3", None, "D4", None, None, None], 46, largo=3)
melodia(0, [(2, "F#5", 2)], 50)
arpegio(1, ["G2", None, "D3", None, "B3", None, None, None], 45, largo=3)
melodia(1, [(1, "E5", 1), (2, "D5", 2)], 48)
arpegio(2, ["E2", None, "B2", None, "G3", None, None, None], 42, largo=3)
melodia(2, [(1.5, "B4", 2.4)], 42)
# 4-6 · crece el árbol
for c, a, voces, b in [(3, ["D3", "A3", "D4", "F#4", "A4", "F#4", "D4", "A3"], ["D4", "F#4", "A4"], "D2"),
                       (4, ["C#3", "A3", "C#4", "E4", "A4", "E4", "C#4", "A3"], ["C#4", "E4", "A4"], "C#2"),
                       (5, ["B2", "F#3", "B3", "D4", "F#4", "D4", "B3", "F#3"], ["B3", "D4", "F#4"], "B1")]:
    arpegio(c, a, 52 + 4 * (c - 3)); cuerdas(c, voces, 44 + 7 * (c - 3)); bajo(c, b, 44 + 6 * (c - 3))
melodia(3, [(0, "A5", 2), (2, "F#5", 1), (3, "G5", 1)], 66)
melodia(4, [(0, "E5", 2.5), (3, "A5", 1)], 68)
melodia(5, [(0, "D6", 2), (2, "C#6", 1), (3, "A5", 1)], 73)
# 7-9 · Dalva
for c, a, voces, b in [(6, ["G2", "D3", "G3", "B3", "D4", "B3", "G3", "D3"], ["B3", "D4", "G4"], "G1"),
                       (7, ["F#2", "D3", "A3", "D4", "F#4", "D4", "A3", "D3"], ["A3", "D4", "F#4"], "F#2"),
                       (8, ["E2", "B2", "G3", "B3", "A2", "E3", "A3", "C#4"], ["B3", "E4", "G4"], "E2")]:
    arpegio(c, a, 54); cuerdas(c, voces, 46); bajo(c, b, 46)
melodia(6, [(0, "B5", 2), (2, "A5", 1), (3, "G5", 1)], 68)
melodia(7, [(0, "F#5", 1.5), (1.5, "G5", .5), (2, "A5", 2)], 67)
melodia(8, [(0, "G5", 1), (1, "F#5", 1), (2, "E5", 2)], 65)
# 10-12 · el teléfono
for c, a, voces, b in [(9, ["B2", "F#3", "B3", "D4", "F#4", "D4", "B3", "F#3"], ["B3", "D4", "F#4"], "B1"),
                       (10, ["G2", "D3", "G3", "B3", "D4", "B3", "G3", "D3"], ["B3", "D4", "G4"], "G1"),
                       (11, ["A2", "E3", "A3", "C#4", "E4", None, None, None], ["A3", "D4", "E4"], "A1")]:
    arpegio(c, a, 56); cuerdas(c, voces, 48); bajo(c, b, 48)
melodia(9, [(0, "D5", 1), (1, "F#5", 1), (2, "B5", 2)], 68)
melodia(10, [(0, "A5", 1), (1, "G5", 1), (2, "D5", 2)], 68)
melodia(11, [(0, "E5", 3.5)], 60)
# 13-14 · vuelve la foto: la misma frase del principio, ahora en mayor
arpegio(12, ["G2", None, "D3", None, "B3", None, None, None], 48, largo=3)
melodia(12, [(2, "F#5", 2)], 56); cuerdas(12, ["B3", "D4"], 34)
arpegio(13, ["A2", None, "E3", None, "A3", "C#4", "E4", "A4"], 54, largo=2)
melodia(13, [(0, "E5", 2), (2, "A5", 2)], 62); cuerdas(13, ["C#4", "E4", "A4"], 48); bajo(13, "A1", 46)
# 15-17 · cierre
arpegio(14, ["D3", "A3", "D4", "F#4", "A4", "F#4", "D4", "A3"], 62)
melodia(14, [(0, "D6", 2), (2, "A5", 2)], 78); cuerdas(14, ["D4", "F#4", "A4"], 62, 8); bajo(14, "D2", 58, 8)
arpegio(15, ["D3", "A3", "D4", "F#4", None, None, None, None], 52, largo=4)
melodia(15, [(0, "F#5", 4)], 62)
for i, s in enumerate(["D2", "A2", "F#3", "D4", "A4"]): pon(0, s, 64 + i * .06, 3, 46)

mid = mido.MidiFile(ticks_per_beat=T); pista = mido.MidiTrack(); mid.tracks.append(pista)
ev = [(0, 0, mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(80)))]
for canal, prog, vol, pan in [(0, 0, 112, 64), (1, 48, 64, 74), (2, 42, 60, 52)]:
    ev += [(0, 0, mido.Message("program_change", channel=canal, program=prog)),
           (0, 0, mido.Message("control_change", channel=canal, control=7, value=vol)),
           (0, 0, mido.Message("control_change", channel=canal, control=10, value=pan)),
           (0, 0, mido.Message("control_change", channel=canal, control=91, value=70))]
for c in range(16):  # pedal del piano, un cambio por compás
    ev += [(int(c * 4 * T) + 20, 1, mido.Message("control_change", channel=0, control=64, value=127)),
           (int((c * 4 + 3.95) * T), 1, mido.Message("control_change", channel=0, control=64, value=0))]
for canal, nota, t, d, v in notas:
    ev += [(int(t * T), 3, mido.Message("note_on", channel=canal, note=nota, velocity=max(1, min(127, v)))),
           (int((t + d) * T), 2, mido.Message("note_off", channel=canal, note=nota))]
antes = 0
for t, _, m in sorted(ev, key=lambda e: (e[0], e[1])):
    m.time = t - antes; antes = t; pista.append(m)
midi, crudo, final = "/tmp/raizes.mid", "/tmp/raizes-crudo.wav", RAIZ / "assets/musica.mp3"
mid.save(midi)
subprocess.run(["fluidsynth", "-ni", "-g", "0.7", "-r", "48000", "-o", "synth.reverb.room-size=0.75", "-o", "synth.reverb.level=0.5",
                "-o", "synth.reverb.damp=0.4", "-F", crudo, "/usr/share/sounds/sf2/FluidR3_GM.sf2", midi], check=True, stdout=subprocess.DEVNULL)
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", crudo, "-af",
                "highpass=f=35,lowpass=f=9000,acompressor=threshold=-22dB:ratio=2:attack=30:release=300,loudnorm=I=-16:TP=-1.5:LRA=11,afade=t=out:st=48:d=2,atrim=0:50,apad=whole_dur=50",
                "-ar", "48000", "-c:a", "libmp3lame", "-b:a", "192k", str(final)], check=True)
