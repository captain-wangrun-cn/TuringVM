from .providers import model


async def new_message(system: str, user: str) -> list[model.Choice]:
    """
    Create a new message dictionary with the given system and user messages.
    """
    return [
        model.Choice(
            role="system",
            content=system
        ),
        model.Choice(
            role="user",
            content=user
        )
    ]