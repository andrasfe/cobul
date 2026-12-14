       IDENTIFICATION DIVISION.
       PROGRAM-ID. FILES.
      * File and ACCEPT operations.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT OUT-FILE ASSIGN TO 'files.out'
               ORGANIZATION IS LINE SEQUENTIAL
               FILE STATUS IS WS-OUT-STATUS.
           SELECT IN-FILE ASSIGN TO 'files.out'
               ORGANIZATION IS LINE SEQUENTIAL
               FILE STATUS IS WS-IN-STATUS.
       DATA DIVISION.
       FILE SECTION.
       FD  OUT-FILE.
       01  OUT-REC.
           05  OUT-KEY      PIC 9(3).
           05  OUT-TEXT     PIC X(7).
       FD  IN-FILE.
       01  IN-REC           PIC X(10).
       WORKING-STORAGE SECTION.
       01  WS-OUT-STATUS    PIC XX.
       01  WS-IN-STATUS     PIC XX.
       01  WS-I             PIC 9(3) VALUE 0.
       01  WS-COUNT         PIC 9(3) VALUE 0.
       01  WS-DATE          PIC 9(6).
       01  WS-ENV           PIC X(10).
       01  WS-EOF           PIC X VALUE 'N'.
           88  AT-EOF       VALUE 'Y'.
       PROCEDURE DIVISION.
       MAIN-PARA.
           ACCEPT WS-DATE FROM DATE
           ACCEPT WS-ENV FROM ENVIRONMENT 'COBUL_TEST_ENV'
           DISPLAY 'ENV=' WS-ENV
           OPEN OUTPUT OUT-FILE
           PERFORM WRITE-ONE VARYING WS-I FROM 1 BY 1 UNTIL WS-I > 3
           CLOSE OUT-FILE
           OPEN INPUT IN-FILE
           PERFORM READ-ONE UNTIL AT-EOF
           CLOSE IN-FILE
           DISPLAY 'COUNT=' WS-COUNT ' STATUS=' WS-IN-STATUS
           STOP RUN.
       WRITE-ONE.
           MOVE WS-I TO OUT-KEY
           MOVE 'RECORD' TO OUT-TEXT
           WRITE OUT-REC.
       READ-ONE.
           READ IN-FILE
               AT END
                   SET AT-EOF TO TRUE
               NOT AT END
                   ADD 1 TO WS-COUNT
                   DISPLAY 'READ ' IN-REC
           END-READ.
