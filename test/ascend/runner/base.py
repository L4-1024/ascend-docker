from ascend.config.case import load_config

class Runner:
    def __init__(self, engine: str):
        self.config = load_config(engine)
    
    def get_supported_cases(self):
        return [item.case for item in self.config]
    
    def get_config_by_case(self, case_val):
        for item in self.config:
            if item.case == case_val:
                return item
        print(f'Unknown case: {case_val}, supported cases: {self.get_supported_cases()}')
        return None
    
    def run(self, case_val):
        print(f"Running {self.__class__.__name__}")

    def batch_run(self):
        for case_val in self.get_supported_cases():
            self.single_run(case_val)
    