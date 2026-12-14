from gunicorn.workers.gthread import ThreadWorker


class WebSocketWorker(ThreadWorker):
    def run(self):
        listener = getattr(self.wsgi, "extensions", {}).get("ws_listener")
        if listener is None:
            return super().run()

        # Gunicorn sets alive=False before waiting for in-flight requests.
        listener.start(lambda: not self.alive)
        try:
            return super().run()
        finally:
            listener.stop()
