from snowflake.snowpark import Session

session = Session.builder.config("connection_name", "retail").create()

print(session.sql(
    "SELECT CURRENT_USER(), CURRENT_ROLE(), CURRENT_WAREHOUSE(), CURRENT_DATABASE()"
).collect())

for row in session.sql("LIST @RETAIL_SALES.RAW.SALES_STAGE").collect():
    print(row["name"], row["size"])

session.close()




