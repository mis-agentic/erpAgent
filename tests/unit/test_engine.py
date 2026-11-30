import pytest

from erp_agent.database.engine import database_engine


@pytest.mark.parametrize(
    "url", ["postgresql+psycopg://u:p@localhost/erp_demo", "mssql+pyodbc://u:p@dsn"]
)
def test_unsupported_backend_is_rejected(url: str) -> None:
    with pytest.raises(ValueError, match="Unsupported database backend"):
        database_engine(url)


def test_supported_backends_build_engines() -> None:
    assert database_engine("sqlite:///:memory:", read=True).dialect.name == "sqlite"
    mysql = database_engine("mysql+pymysql://u:p@127.0.0.1:3307/erp_demo", read=True)
    assert mysql.dialect.name == "mysql"
