import typer

app = typer.Typer()


@app.callback()
def callback() -> None:
    """{package}"""


@app.command()
def version() -> None:
    """Print the version."""
    typer.echo("0.1.0")


def main() -> None:
    """Run the command line."""
    app()


if __name__ == "__main__":
    main()
