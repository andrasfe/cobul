       IDENTIFICATION DIVISION.
       PROGRAM-ID. FUZZ.
      * For the paragraph fuzzer (cobul/parafuzz.py): a paragraph whose
      * branches depend on a number, a flag, a table element, a computed
      * value, the status of a READ and the result of a CALL.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT IN-FILE ASSIGN TO 'fuzz.in'
               ORGANIZATION IS LINE SEQUENTIAL
               FILE STATUS IS WS-STATUS.
       DATA DIVISION.
       FILE SECTION.
       FD  IN-FILE.
       01  IN-REC.
           05  IN-KIND      PIC X.
           05  IN-AMOUNT    PIC 9(5).
       WORKING-STORAGE SECTION.
       01  WS-STATUS        PIC XX VALUE '00'.
       01  WS-LIMIT         PIC 9(5) VALUE 500.
       01  WS-RATE          PIC 9V99 VALUE 1.50.
       01  WS-TOTAL         PIC 9(7)V99 VALUE 0.
       01  WS-MODE          PIC X VALUE 'N'.
           88  MODE-STRICT  VALUE 'S'.
           88  MODE-NORMAL  VALUE 'N'.
       01  WS-CODES.
           05  WS-CODE      PIC XX OCCURS 3 TIMES VALUE 'AA'.
       01  WS-RC            PIC S9(4) COMP VALUE 0.
       01  WS-UNUSED        PIC X(10) VALUE 'UNTOUCHED'.
       01  WS-RESULT        PIC X(12) VALUE SPACES.
       PROCEDURE DIVISION.
       MAIN-PARA.
           PERFORM CLASSIFY-PARA
           DISPLAY 'RESULT=' WS-RESULT
           PERFORM READ-PARA
           DISPLAY 'RESULT=' WS-RESULT
           PERFORM CALL-PARA
           DISPLAY 'RESULT=' WS-RESULT
           STOP RUN.
       CLASSIFY-PARA.
           COMPUTE WS-TOTAL = WS-LIMIT * WS-RATE
           IF WS-LIMIT > 1000 AND MODE-STRICT
               MOVE 'STRICT-HIGH' TO WS-RESULT
           ELSE
               IF WS-TOTAL > 9000
                   MOVE 'BIG-TOTAL' TO WS-RESULT
               ELSE
                   IF WS-CODE (2) = 'ZZ'
                       MOVE 'CODE-ZZ' TO WS-RESULT
                   ELSE
                       PERFORM DEFAULT-PARA
                   END-IF
               END-IF
           END-IF.
       DEFAULT-PARA.
           MOVE 'DEFAULT' TO WS-RESULT.
       READ-PARA.
           READ IN-FILE
               AT END
                   MOVE 'NO-RECORD' TO WS-RESULT
               NOT AT END
                   IF IN-KIND = 'X' AND IN-AMOUNT > 100
                       MOVE 'BIG-X' TO WS-RESULT
                   ELSE
                       MOVE 'RECORD' TO WS-RESULT
                   END-IF
           END-READ
           IF WS-STATUS = '35'
               MOVE 'NO-FILE' TO WS-RESULT
           END-IF.
       CALL-PARA.
           CALL 'FUZZSUB' USING WS-RC
               ON EXCEPTION
                   MOVE 'NO-SUB' TO WS-RESULT
               NOT ON EXCEPTION
                   IF WS-RC = 8
                       MOVE 'SUB-SAID-8' TO WS-RESULT
                   ELSE
                       MOVE 'SUB-OK' TO WS-RESULT
                   END-IF
           END-CALL.
