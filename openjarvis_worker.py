"""Runs the genuine OpenJarvis SDK in its own installed Python environment.
No tools are passed to the SDK; local desktop tool execution is reviewed separately.
"""
import json
import sys

def main():
    try:
        request=json.loads(sys.stdin.buffer.read().decode("utf-8"))
        from openjarvis import Jarvis
        from openjarvis.core.config import JarvisConfig
        config=JarvisConfig()
        config.engine.ollama_host="http://127.0.0.1:11434"
        config.telemetry.enabled=False
        config.telemetry.gpu_metrics=False
        with Jarvis(config=config, engine_key="ollama", model=request["model"]) as jarvis:
            result=jarvis.ask(request["prompt"], context=False, temperature=0.1, max_tokens=1200)
        payload={"ok":True,"text":result}
    except Exception as exc:
        payload={"ok":False,"error":type(exc).__name__+": "+str(exc)[:400]}
    print("JARVIS_RESULT:"+json.dumps(payload,ensure_ascii=True),flush=True)
if __name__=="__main__":
    main()
