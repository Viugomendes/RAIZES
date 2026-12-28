import subprocess,os,json
L=[("l01","Esta foto está perdiendo los nombres.",0.55),
("l02","En mil novecientos sesenta y uno, todos sabían quiénes eran.",0.45),
("l03","Hoy, casi nadie.",0.75),
("l04","Raízes guarda a tu familia en un árbol.",0.35),
("l05","Abuelos, hijos, nietos: cada uno en su sitio.",0.7),
("l06","Cada persona tiene su página. Sus fotos, su historia, y hasta lo que siempre repite.",0.6),
("l07","Y es privado: solo entra tu familia.",0.7),
("l08","¿Y ella? ¿Quién es?",1.5),
("l09","Es Dalva. La abuela.",0.8),
("l10","Que no se pierda ningún nombre.",0.5),
("l11","Raízes es gratis. Búscalo en Guit Jab.",3.0)]
P=os.environ.get('HTTPS_PROXY');t=0.15;out=[];parts=[]
ps=[subprocess.Popen(['edge-tts',*(['--proxy',P] if P else []),'--voice','es-ES-AlvaroNeural','--rate=+4%','--text',x,'--write-media',f'{n}.mp3']) for n,x,_ in L]
assert all(p.wait()==0 for p in ps)
subprocess.run('ffmpeg -v error -y -f lavfi -i anullsrc=r=48000:cl=mono -t 0.15 s0.wav',shell=True,check=True);parts=['s0.wav']
for n,x,g in L:
    subprocess.run(f'ffmpeg -v error -y -i {n}.mp3 -af "silenceremove=start_periods=1:start_threshold=-45dB,areverse,silenceremove=start_periods=1:start_threshold=-45dB,areverse,apad=pad_dur={g}" -ar 48000 -ac 1 {n}.wav',shell=True,check=True)
    d=float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',f'{n}.wav']))
    out.append((n,round(t,2),round(t+d-g,2),x));t+=d;parts.append(f'{n}.wav')
open('list.txt','w').write(''.join(f"file '{p}'\n" for p in parts))
subprocess.run('ffmpeg -v error -y -f concat -i list.txt -c:a pcm_s16le voz.wav',shell=True,check=True)
json.dump(out,open('lineas.json','w'),ensure_ascii=False)
for o in out:print(*o)
print('total',round(t,2))
