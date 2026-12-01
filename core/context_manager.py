async def new_message(system: str, user: str) -> list[dict]:
    """
    Create a new message dictionary with the given system and user messages.
    """
    return [
        {
            "role": "system",
            "content": system,
        },
        {
            "role": "user",
            "content": user,
        }
    ]