      * A copybook of the PROCEDURE DIVISION that has SQL in it.
       DELETE-STAFF.
           EXEC SQL
               DELETE FROM DEMO.STAFF
                WHERE DEPT = :IN-DEPT
           END-EXEC.
           IF SQLCODE = 100
               MOVE 'NOTHING TO DELETE' TO WS-MESSAGE
           ELSE
               IF SQLERRD(3) > 10
                   EXEC SQL
                       ROLLBACK
                   END-EXEC
                   MOVE 'TOO MANY' TO WS-MESSAGE
               END-IF
           END-IF.
