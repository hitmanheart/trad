from share.governance import ServiceGovernanceBase


class TestOrchestrator(ServiceGovernanceBase):
    def __init__(self, config_manager=None):
        print("Starting TestOrchestrator initialization...")
        super().__init__("test_orchestrator", config_manager)
        print("TestOrchestrator initialized successfully")

try:
    orchestrator = TestOrchestrator()
    print("Test passed!")
except Exception as e:
    print(f"Error: {e}")
    import traceback
    traceback.print_exc()
