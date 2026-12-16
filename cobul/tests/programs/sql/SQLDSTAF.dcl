      * As DCLGEN makes it: the table, and an item for its rows.
           EXEC SQL DECLARE DEMO.STAFF TABLE
           ( STAFF_ID                       CHAR(4) NOT NULL,
             STAFF_NAME                     VARCHAR(20) NOT NULL,
             PAY                            DECIMAL(7, 0)
           ) END-EXEC.
       01  DCLSTAFF.
           10 STAFF-ID             PIC X(4).
           10 STAFF-NAME.
              49 STAFF-NAME-LEN    PIC S9(4) USAGE COMP.
              49 STAFF-NAME-TEXT   PIC X(20).
           10 PAY                  PIC S9(7)V USAGE COMP-3.
