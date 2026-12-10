from tools.check_doc_names import stale_names


def test_every_code_name_and_path_in_the_documents_exists() -> None:
    assert stale_names() == []
