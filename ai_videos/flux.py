import sys, shutil, time, base64
from gradio_client import Client
prompt, out = sys.argv[1], sys.argv[2]
c = Client('black-forest-labs/FLUX.1-schnell', verbose=False, token='hf_proxyinjectedplaceholder000000000000')
t=time.time()
r, seed = c.predict(prompt, 0, True, 576, 1024, 4, api_name="/infer")
p = r.get('path') if isinstance(r, dict) else r
shutil.copy(p, out); print(round(time.time()-t), "s saved", out)
