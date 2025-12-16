import importlib


def test_contract_module_importable():
    mod = importlib.import_module("share.contracts.data_operation_service_contract")
    assert hasattr(mod, "UnifiedDownloadInput")
    assert hasattr(mod, "UnifiedDownloadOutput")
    assert hasattr(mod, "IO_MATRIX")


def test_default_input_build():
    mod = importlib.import_module("share.contracts.data_operation_service_contract")
    default = mod.build_default_input()
    assert isinstance(default, dict)
    assert default.get("dry_run") is False


def test_io_matrix_fields():
    mod = importlib.import_module("share.contracts.data_operation_service_contract")
    matrix = mod.IO_MATRIX
    assert "dry_run" in matrix.input_fields
    assert "success" in matrix.output_fields
    assert matrix.input_fields["dry_run"] == "bool"
    assert matrix.output_fields["trace_id"] == "str"
