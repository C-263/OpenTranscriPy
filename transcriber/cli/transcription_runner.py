import json
from pathlib import Path

from transcriber.audio import AudioSplitter
from transcriber.speech.speech_engine import SpeechEngine
from transcriber.jobs.transcription_job import TranscriptionJob


class TranscriptionRunner:
    CACHE_DIR = Path(__file__).resolve().parents[2] / "cache_transcricao"

    def __init__(self, config: dict):
        self.engine_name = config["engine"]
        self.model_config = config["model_config"]
        self.audio_path = config["audio_path"]
        self.block_duration = config["block_duration"]
        self.job_name = config["job_name"]

    def run(self) -> str | None:
        job = self._setup_job()

        if job is False:
            return None

        splitter = AudioSplitter(
            self.audio_path,
            self.block_duration
        )
        partes = splitter.split()
        engine = self._build_engine()

        texto_final = self._process_blocks(
            job,
            partes,
            splitter,
            engine
        )

        print("\n🧾 Formatando...\n")
        final_file = job.final_path
        print(f"✅ Final: {final_file}")
        print("\n🏁 FIM")

        return final_file

    def _build_engine(self) -> SpeechEngine:
        return SpeechEngine(
            engine_name=self.engine_name,
            model_config=self.model_config,
        )

    def _setup_job(self) -> TranscriptionJob | bool:
        job = TranscriptionJob(
            cache_dir=self.CACHE_DIR,
            audio_path=self.audio_path,
            job_name=self.job_name,
        )

        if job.select_job() is False:
            return False

        return job

    def _process_blocks(
        self,
        job: TranscriptionJob,
        partes,
        splitter: AudioSplitter,
        engine: SpeechEngine,
    ) -> list:
        import gc
        import time

        idioma = self.model_config.get("lang", "pt-br")
        texto_final = []

        print(f"✅ {len(partes)} blocos")
        print("\n🧠 Processando...\n")

        for i in range(len(partes)):
            if job.block_exists(i):
                print(f"⏩ Bloco {i + 1} em cache")
                bloco = self._deserializar(job.load_block(i))
            else:
                inicio_parte = time.perf_counter()
                metadata = splitter._chunks[i]

                timestamp = self._seconds_to_hms(metadata["start"])
                audio = partes[i]

                try:
                    raw = engine.transcribe(
                        audio,
                        idioma=idioma
                    )
                finally:
                    del audio
                    partes.release(i)

                if isinstance(raw, dict):
                    texto = raw.get("text", "").strip()
                    texto = texto or "[Erro: não reconhecido]"
                    bloco = {
                        **raw,
                        "text": f"[{timestamp}] {texto}"
                    }
                else:
                    texto = (raw or "").strip()
                    texto = texto or "[Erro: não reconhecido]"
                    bloco = f"[{timestamp}] {texto}"

                duracao = time.perf_counter() - inicio_parte
                print(
                    f"🎧 Bloco {i + 1} concluído em {duracao:.2f}s"
                )

                job.save_block(
                    i,
                    self._serializar(bloco)
                )

                del raw
                gc.collect()

            texto_final.append(bloco)

            job.save_final([
                self._serializar(item)
                for item in texto_final
            ])

        return texto_final

    @staticmethod
    def _seconds_to_hms(segundos: float) -> str:
        h = int(segundos // 3600)
        m = int((segundos % 3600) // 60)
        s = int(segundos % 60)
        return f"{h:02}:{m:02}:{s:02}"

    @staticmethod
    def _serializar(bloco) -> str:
        if isinstance(bloco, dict):
            return json.dumps(bloco, ensure_ascii=False)
        return bloco or ""

    @staticmethod
    def _deserializar(raw):
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return raw