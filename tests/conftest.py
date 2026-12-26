def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "mysql_only: run in the database job with MySQL and no Redis or Nginx",
    )
