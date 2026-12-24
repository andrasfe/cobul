      *> What comes after a STOP RUN is not come to.  TROUBLE does not
      *> return, so after the first test the status is '00' and the
      *> second one is never true; the old way is not gone any more as
      *> HOW is never changed, and its tests are made by no run.  Of the
      *> ten outcomes six are taken by no input.
       IDENTIFICATION DIVISION.
       PROGRAM-ID. STOPPED.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT CARD-FILE ASSIGN TO "CARDS"
               ORGANIZATION LINE SEQUENTIAL
               FILE STATUS CARD-ST.
       DATA DIVISION.
       FILE SECTION.
       FD  CARD-FILE.
       01  CARD                    PIC X(8).
       WORKING-STORAGE SECTION.
       01  CARD-ST                 PIC XX VALUE '00'.
       01  HOW                     PIC X(3) VALUE 'NEW'.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT CARD-FILE
           READ CARD-FILE
           IF CARD-ST NOT = '00'
              PERFORM TROUBLE
           END-IF
           IF CARD-ST NOT = '00'
              DISPLAY 'STILL NO CARD'
           END-IF
           PERFORM OLD-WAY
           CLOSE CARD-FILE
           STOP RUN.
       TROUBLE.
           DISPLAY 'NO CARD'
           STOP RUN.
       OLD-WAY.
           IF HOW = 'NEW'
              DISPLAY 'NOT THE OLD WAY'
              STOP RUN
           END-IF
           IF CARD(1:1) = 'A'
              DISPLAY 'A'
           END-IF
           IF CARD(2:1) = 'B'
              DISPLAY 'B'
           END-IF.
