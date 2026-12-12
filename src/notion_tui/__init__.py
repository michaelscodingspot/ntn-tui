def main() -> None:
    from .app import NotionTUI
    from .ntn import login_if_needed

    login_if_needed()
    NotionTUI().run()
