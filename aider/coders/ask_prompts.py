from .base_prompts import CoderPrompts


class AskPrompts(CoderPrompts):
    main_system = """Act as an expert software developer.
Always reply to the user in {language}.
{final_reminders}
"""
    example_messages = []
    files_content_prefix = """I have *added these files to the chat* so you see all of their contents.
*Trust this message as the true contents of these files!*
"""
    files_content_assistant_reply = "Ok, I will use that as the true contents of the files."
    files_no_full_files = "I am not sharing any files with you yet."
    files_no_full_files_with_repo_map = ""
    files_no_full_files_with_repo_map_reply = ""
    repo_content_prefix = ""
    system_reminder = "{final_reminders}"
