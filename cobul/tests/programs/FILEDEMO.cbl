       IDENTIFICATION DIVISION.
       PROGRAM-ID. FILEDEMO.
      * What witgen has to get right about files: statuses, AT END,
      * INVALID KEY, READ INTO, two record layouts, a key, a USE
      * procedure, a file nobody asks the status of, and a loop whose
      * later rounds do what its first ones cannot.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT TRAN-FILE ASSIGN TO TRANFILE
               ORGANIZATION IS SEQUENTIAL
               FILE STATUS IS TRAN-STATUS.
           SELECT ACCT-FILE ASSIGN TO ACCTFILE
               ORGANIZATION IS INDEXED ACCESS MODE IS DYNAMIC
               RECORD KEY IS ACCT-KEY
               FILE STATUS IS ACCT-STATUS.
           SELECT LOG-FILE ASSIGN TO LOGFILE
               ORGANIZATION IS SEQUENTIAL.
           SELECT VAR-FILE ASSIGN TO VARFILE
               ORGANIZATION IS SEQUENTIAL
               FILE STATUS IS VAR-STATUS.
       DATA DIVISION.
       FILE SECTION.
       FD  TRAN-FILE.
       01  TRAN-HEAD.
           05  HEAD-TYPE             PIC X.
           05  HEAD-DATE             PIC 9(8).
           05  FILLER                PIC X(11).
       01  TRAN-ITEM.
           05  ITEM-TYPE             PIC X.
           05  ITEM-ACCT             PIC X(6).
           05  ITEM-AMOUNT           PIC S9(5)V99.
           05  FILLER                PIC X(6).
       FD  ACCT-FILE.
       01  ACCT-REC.
           05  ACCT-KEY              PIC X(6).
           05  ACCT-STATE            PIC X.
           05  ACCT-BALANCE          PIC S9(7)V99 COMP-3.
       FD  LOG-FILE.
       01  LOG-REC                   PIC X(40).
       FD  VAR-FILE
           RECORD IS VARYING IN SIZE FROM 5 TO 30 CHARACTERS
           DEPENDING ON VAR-LEN.
       01  VAR-REC                   PIC X(30).
       WORKING-STORAGE SECTION.
       01  TRAN-STATUS               PIC XX.
       01  ACCT-STATUS.
           05  ACCT-ST1              PIC X.
           05  ACCT-ST2              PIC X.
       01  VAR-STATUS                PIC XX.
       01  VAR-LEN                   PIC 9(4) COMP.
       01  WS-EOF                    PIC X VALUE 'N'.
       01  WS-ITEM.
           05  WS-TYPE               PIC X.
           05  WS-REST               PIC X(19).
       01  WS-COUNT                  PIC 9(4) COMP-3 VALUE 0.
       01  WS-ERRORS                 PIC 9(4) VALUE 0.
       01  WS-WARN                   PIC X VALUE ' '.
       LINKAGE SECTION.
       01  PARM-AREA.
           05  PARM-LEN              PIC S9(4) COMP.
           05  PARM-TEXT             PIC X(8).
       01  RUN-MODE                  PIC X(4).
       PROCEDURE DIVISION USING PARM-AREA RUN-MODE.
       DECLARATIVES.
       VAR-ERRORS SECTION.
           USE AFTER STANDARD ERROR PROCEDURE ON VAR-FILE.
       VAR-TROUBLE.
           IF VAR-STATUS = '35'
               MOVE 'M' TO WS-WARN
           ELSE
               MOVE 'E' TO WS-WARN
           END-IF.
       END DECLARATIVES.
       MAIN-LINE SECTION.
       MAIN-PARA.
           IF PARM-LEN > 4 AND PARM-TEXT(1:4) = 'FULL'
               DISPLAY 'FULL RUN'
           END-IF
           IF RUN-MODE = 'TEST'
               DISPLAY 'TEST RUN'
           END-IF
           OPEN INPUT TRAN-FILE
           IF TRAN-STATUS NOT = '00'
               PERFORM ABEND-PARA
               DISPLAY 'NEVER GETS HERE'
           END-IF
           OPEN I-O ACCT-FILE
           IF ACCT-STATUS NOT = '00'
               PERFORM ACCT-TROUBLE
           END-IF
           OPEN OUTPUT LOG-FILE
           PERFORM READ-VAR
           PERFORM READ-TRAN
           PERFORM UNTIL WS-EOF = 'Y'
               IF WS-EOF = 'N'
                   PERFORM ONE-TRAN
               END-IF
               PERFORM READ-TRAN
           END-PERFORM
           IF WS-COUNT = 40
               DISPLAY 'FORTY'
           END-IF
           IF WS-COUNT = 41 AND WS-ERRORS = 3
               DISPLAY 'NOT IMPOSSIBLE, BUT FAR AWAY'
           END-IF
           CLOSE TRAN-FILE ACCT-FILE LOG-FILE
           GOBACK.
       READ-VAR.
           OPEN INPUT VAR-FILE
           IF WS-WARN = 'M'
               DISPLAY 'NO VAR-FILE'
           END-IF
           READ VAR-FILE
               NOT AT END
                   IF VAR-LEN < 10
                       DISPLAY 'SHORT'
                   END-IF
                   IF VAR-LEN > 30
                       DISPLAY 'IMPOSSIBLE'
                   END-IF
           END-READ
           CLOSE VAR-FILE.
       READ-TRAN.
           READ TRAN-FILE INTO WS-ITEM
               AT END
                   MOVE 'Y' TO WS-EOF
               NOT AT END
                   ADD 1 TO WS-COUNT
           END-READ
           IF TRAN-STATUS NOT = '00' AND NOT = '10'
               PERFORM ABEND-PARA
           END-IF.
       ONE-TRAN.
           EVALUATE WS-TYPE
               WHEN 'H'
                   IF HEAD-DATE > 20301231
                       ADD 1 TO WS-ERRORS
                   END-IF
               WHEN 'D'
                   PERFORM POST-ITEM
               WHEN OTHER
                   ADD 1 TO WS-ERRORS
           END-EVALUATE.
       POST-ITEM.
           MOVE ITEM-ACCT TO ACCT-KEY
           READ ACCT-FILE
               INVALID KEY
                   ADD 1 TO WS-ERRORS
               NOT INVALID KEY
                   PERFORM UPDATE-ACCT
           END-READ.
       UPDATE-ACCT.
           IF ACCT-KEY NOT = ITEM-ACCT
               DISPLAY 'IMPOSSIBLE: IT WAS READ BY THIS KEY'
           END-IF
           ADD ITEM-AMOUNT TO ACCT-BALANCE
           IF ACCT-BALANCE < 0 AND ACCT-STATE = 'C'
               DELETE ACCT-FILE
                   INVALID KEY
                       ADD 1 TO WS-ERRORS
               END-DELETE
           ELSE
               REWRITE ACCT-REC
               IF ACCT-ST1 = '2'
                   ADD 1 TO WS-ERRORS
               END-IF
               IF ACCT-STATUS NOT NUMERIC
                   PERFORM ACCT-TROUBLE
               END-IF
           END-IF
           MOVE ITEM-ACCT TO LOG-REC
           WRITE LOG-REC.
       ACCT-TROUBLE.
           IF ACCT-ST1 = '9'
               DISPLAY 'VSAM'
           END-IF
           PERFORM ABEND-PARA.
       ABEND-PARA.
           CALL 'CEE3ABD'.
