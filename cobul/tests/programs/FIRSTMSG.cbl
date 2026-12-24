      *> A form is checked field by field, and only the first message
      *> is kept: what a later check says is seen only where every
      *> field before it was given, and given right.  The fields come
      *> by name, one record each, in any order; one that is not given
      *> is blank.
       IDENTIFICATION DIVISION.
       PROGRAM-ID. FIRSTMSG.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT FORMS ASSIGN TO "FORMS"
               ORGANIZATION IS LINE SEQUENTIAL
               FILE STATUS IS WS-FS.
       DATA DIVISION.
       FILE SECTION.
       FD  FORMS.
       01  FORM-REC.
           05  FORM-FIELD            PIC X(12).
           05  FORM-VALUE            PIC X(10).
       WORKING-STORAGE SECTION.
       01  WS-FS                     PIC XX.
       01  WS-DONE                   PIC X VALUE 'N'.
       01  WS-SCREEN.
           05  SC-NAME               PIC X(10).
           05  SC-STATE              PIC X(2).
           05  SC-GRADE              PIC X.
           05  SC-MONTH              PIC X(2).
       01  WS-FORM.
           05  FO-NAME               PIC X(10).
           05  FO-STATE              PIC X(2).
           05  FO-GRADE              PIC X.
           05  FO-MONTH              PIC X(2).
           05  FO-MONTH-N REDEFINES FO-MONTH PIC 99.
       01  WS-ERROR                  PIC X.
           88  FORM-OK               VALUE '0'.
           88  FORM-WRONG            VALUE '1'.
       01  WS-MESSAGE                PIC X(30).
           88  NO-MESSAGE            VALUE SPACES.
           88  NAME-MISSING          VALUE 'A NAME IS WANTED'.
           88  NAME-WRONG            VALUE 'A NAME HAS LETTERS ONLY'.
           88  STATE-MISSING         VALUE 'A STATE IS WANTED'.
           88  STATE-WRONG           VALUE 'NO SUCH STATE'.
           88  GRADE-WRONG           VALUE 'A GRADE IS ONE OF A TO E'.
           88  MONTH-WRONG           VALUE 'A MONTH IS 01 TO 12'.
       PROCEDURE DIVISION.
       0000-MAIN.
           OPEN INPUT FORMS.
           PERFORM 1000-FORM THRU 1000-EXIT UNTIL WS-DONE = 'Y'.
           CLOSE FORMS.
           STOP RUN.
       1000-FORM.
           INITIALIZE WS-SCREEN.
           PERFORM 1100-FIELD THRU 1100-EXIT
               UNTIL FORM-FIELD = 'SEND' OR WS-DONE = 'Y'.
           IF WS-DONE = 'Y'
               GO TO 1000-EXIT
           END-IF.
           MOVE SPACES TO FORM-FIELD.
           PERFORM 2000-RECEIVE THRU 2000-EXIT.
           PERFORM 3000-CHECK THRU 3000-EXIT.
           DISPLAY WS-MESSAGE.
       1000-EXIT.
           EXIT.
       1100-FIELD.
           READ FORMS
               AT END
                   MOVE 'Y' TO WS-DONE
                   GO TO 1100-EXIT
           END-READ.
           EVALUATE FORM-FIELD
               WHEN 'NAME'   MOVE FORM-VALUE TO SC-NAME
               WHEN 'STATE'  MOVE FORM-VALUE TO SC-STATE
               WHEN 'GRADE'  MOVE FORM-VALUE TO SC-GRADE
               WHEN 'MONTH'  MOVE FORM-VALUE TO SC-MONTH
           END-EVALUATE.
       1100-EXIT.
           EXIT.
       2000-RECEIVE.
           IF SC-NAME = '*' OR SC-NAME = SPACES
               MOVE LOW-VALUES TO FO-NAME
           ELSE
               MOVE SC-NAME TO FO-NAME
           END-IF.
           IF SC-STATE = '*' OR SC-STATE = SPACES
               MOVE LOW-VALUES TO FO-STATE
           ELSE
               MOVE SC-STATE TO FO-STATE
           END-IF.
           MOVE SC-GRADE TO FO-GRADE.
           MOVE SC-MONTH TO FO-MONTH.
       2000-EXIT.
           EXIT.
       3000-CHECK.
           SET NO-MESSAGE TO TRUE.
           SET FORM-OK TO TRUE.
           PERFORM 3100-NAME THRU 3100-EXIT.
           PERFORM 3200-STATE THRU 3200-EXIT.
           PERFORM 3300-GRADE THRU 3300-EXIT.
           PERFORM 3400-MONTH THRU 3400-EXIT.
           IF FORM-WRONG
               DISPLAY 'NOT TAKEN'
           ELSE
               DISPLAY 'TAKEN'
           END-IF.
       3000-EXIT.
           EXIT.
       3100-NAME.
           IF FO-NAME = LOW-VALUES OR FO-NAME = SPACES
               SET FORM-WRONG TO TRUE
               IF NO-MESSAGE
                   SET NAME-MISSING TO TRUE
               END-IF
               GO TO 3100-EXIT
           END-IF.
           IF FO-NAME IS NOT ALPHABETIC
               SET FORM-WRONG TO TRUE
               IF NO-MESSAGE
                   SET NAME-WRONG TO TRUE
               END-IF
           END-IF.
       3100-EXIT.
           EXIT.
       3200-STATE.
           IF FO-STATE = LOW-VALUES OR FO-STATE = SPACES
               SET FORM-WRONG TO TRUE
               IF NO-MESSAGE
                   SET STATE-MISSING TO TRUE
               END-IF
               GO TO 3200-EXIT
           END-IF.
           IF FO-STATE NOT = 'AZ' AND FO-STATE NOT = 'NY'
              AND FO-STATE NOT = 'TX'
               SET FORM-WRONG TO TRUE
               IF NO-MESSAGE
                   SET STATE-WRONG TO TRUE
               END-IF
           END-IF.
       3200-EXIT.
           EXIT.
       3300-GRADE.
           IF FO-GRADE < 'A' OR FO-GRADE > 'E'
               SET FORM-WRONG TO TRUE
               IF NO-MESSAGE
                   SET GRADE-WRONG TO TRUE
               END-IF
           END-IF.
       3300-EXIT.
           EXIT.
       3400-MONTH.
           IF FO-MONTH IS NOT NUMERIC
              OR FO-MONTH-N < 1 OR FO-MONTH-N > 12
               SET FORM-WRONG TO TRUE
               IF NO-MESSAGE
                   SET MONTH-WRONG TO TRUE
               END-IF
           END-IF.
       3400-EXIT.
           EXIT.
