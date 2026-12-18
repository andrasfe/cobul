       IDENTIFICATION DIVISION.
       PROGRAM-ID. TABFILL.
      * A table is filled from one file, record after record; each
      * record of a second file is then looked up in it.  For the
      * tests of direct.py: what an element of the table holds comes
      * from the n-th record that was read.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT KEY-FILE ASSIGN TO 'KEYS'
               ORGANIZATION IS SEQUENTIAL FILE STATUS IS KEY-ST.
           SELECT ASK-FILE ASSIGN TO 'ASKS'
               ORGANIZATION IS SEQUENTIAL FILE STATUS IS ASK-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  KEY-FILE.
       01  KEY-REC.
           05 KR-KEY           PIC X(3).
           05 KR-KIND          PIC X.
           05 KR-LIMIT         PIC 9(4).
       FD  ASK-FILE.
       01  ASK-REC.
           05 AR-KEY           PIC X(3).
           05 AR-AMOUNT        PIC 9(4).
       WORKING-STORAGE SECTION.
       01  KEY-ST              PIC XX.
       01  ASK-ST              PIC XX.
       01  KEY-END             PIC X VALUE 'N'.
       01  ASK-END             PIC X VALUE 'N'.
       01  FOUND               PIC X VALUE 'N'.
       01  TAB-AREA.
           05 TAB-COUNT       PIC 9(2) VALUE 0.
           05 TAB-ENTRY OCCURS 20 TIMES.
              10 TE-KEY        PIC X(3).
              10 TE-KIND       PIC X.
              10 TE-LIMIT      PIC 9(4).
       01  I                   PIC 9(2).
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT KEY-FILE
           PERFORM UNTIL KEY-END = 'Y'
              READ KEY-FILE
                 AT END MOVE 'Y' TO KEY-END
                 NOT AT END
                    IF TAB-COUNT < 20
                       ADD 1 TO TAB-COUNT
                       MOVE KEY-REC TO TAB-ENTRY (TAB-COUNT)
                    END-IF
              END-READ
           END-PERFORM
           CLOSE KEY-FILE
           OPEN INPUT ASK-FILE
           PERFORM UNTIL ASK-END = 'Y'
              READ ASK-FILE
                 AT END MOVE 'Y' TO ASK-END
                 NOT AT END PERFORM LOOK-UP
              END-READ
           END-PERFORM
           CLOSE ASK-FILE
           STOP RUN.
       LOOK-UP.
           MOVE 'N' TO FOUND
           PERFORM VARYING I FROM 1 BY 1
                   UNTIL I > TAB-COUNT OR FOUND = 'Y'
              IF TE-KEY (I) = AR-KEY
                 MOVE 'Y' TO FOUND
                 EVALUATE TE-KIND (I)
                    WHEN 'A'
                       DISPLAY 'KIND A'
                    WHEN 'B'
                       IF AR-AMOUNT > TE-LIMIT (I)
                          DISPLAY 'OVER THE LIMIT'
                       ELSE
                          DISPLAY 'WITHIN THE LIMIT'
                       END-IF
                    WHEN OTHER
                       DISPLAY 'ANOTHER KIND'
                 END-EVALUATE
              END-IF
           END-PERFORM
           IF FOUND = 'N'
              DISPLAY 'NOT IN THE TABLE'
           END-IF.
