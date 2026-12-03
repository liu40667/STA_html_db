class QueueWriter:
    """
    Proxy class that mimics DBManager's batch insert interface but instead
    packages calls as messages and writes them to a multiprocessing.Queue.
    """
    def __init__(self, write_queue):
        self.write_queue = write_queue

    def insert_timing_paths_bulk(self, paths):
        self.write_queue.put({"action": "insert_timing_paths_bulk", "args": (paths,)})

    def insert_skip_errors_bulk(self, rows):
        self.write_queue.put({"action": "insert_skip_errors_bulk", "args": (rows,)})

    def insert_clock_transition_bulk(self, batch):
        self.write_queue.put({"action": "insert_clock_transition_bulk", "args": (batch,)})

    def insert_data_transition_bulk(self, batch):
        self.write_queue.put({"action": "insert_data_transition_bulk", "args": (batch,)})

    def insert_capacitance_bulk(self, batch):
        self.write_queue.put({"action": "insert_capacitance_bulk", "args": (batch,)})

    def insert_min_pulse_bulk(self, batch):
        self.write_queue.put({"action": "insert_min_pulse_bulk", "args": (batch,)})

    def insert_noise_bulk(self, batch):
        self.write_queue.put({"action": "insert_noise_bulk", "args": (batch,)})

    def insert_noise_detail_bulk(self, batch):
        self.write_queue.put({"action": "insert_noise_detail_bulk", "args": (batch,)})

    def insert_double_switch_si_bulk(self, batch):
        self.write_queue.put({"action": "insert_double_switch_si_bulk", "args": (batch,)})

    def merge_temp_db(self, temp_db_path, view_id, task_id="", metadata=None):
        self.write_queue.put({
            "action": "merge_temp_db_task",
            "args": (temp_db_path, view_id),
            "kwargs": {
                "task_id": task_id,
                "metadata": metadata or {},
            },
        })
