       IDENTIFICATION DIVISION.
       PROGRAM-ID. WITDEMO.
      * For witgen.py: a CICS program whose branches need an entry
      * value, a part of the communication area, fields of a received
      * map and the result of a READ.  READ-PARA is only reached when
      * three edits pass in the same run.  It tests a copy it makes of
      * a field of the record, and an item that nothing ever sets.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-RESP          PIC S9(8) COMP.
       01  WS-STATE.
           05  WS-STEP      PIC X.
               88  STEP-NEW     VALUE LOW-VALUE SPACE.
           05  WS-OLD-NAME  PIC X(8).
       01  WS-MAP.
           05  MAP-ID       PIC X(4).
           05  MAP-COUNT    PIC X(4).
           05  MAP-YEAR     PIC X(4).
           05  MAP-NAME     PIC X(8).
       01  WS-EDIT          PIC X(4).
       01  WS-FLAG          PIC X.
           88  EDIT-OK      VALUE 'Y'.
       01  WS-ERRORS        PIC 9 VALUE 0.
       01  WS-YEAR.
           05  WS-CC        PIC 99.
           05  WS-YY        PIC 99.
       01  WS-REC.
           05  REC-ID       PIC X(4).
           05  REC-STATUS   PIC X.
           05  REC-PLAN     PIC X(3).
       01  WS-PLAN.
           05  WS-PLAN-X    PIC X(3).
           05  WS-PLAN-N REDEFINES WS-PLAN-X PIC 9(3).
               88  PLAN-SPECIAL VALUES 250, 300 THRU 310.
       01  WS-MODE          PIC X VALUE 'A'.
       LINKAGE SECTION.
       01  DFHCOMMAREA      PIC X(9).
       PROCEDURE DIVISION.
       MAIN-PARA.
           IF EIBCALEN = 0
               DISPLAY 'FIRST ENTRY'
               GO TO DONE-PARA
           END-IF
           MOVE DFHCOMMAREA TO WS-STATE
           IF EIBAID = '3'
               DISPLAY 'EXIT'
               GO TO DONE-PARA
           END-IF
           IF STEP-NEW
               DISPLAY 'NOTHING SHOWN YET'
               GO TO DONE-PARA
           END-IF
           EXEC CICS RECEIVE MAP('M') INTO(WS-MAP) RESP(WS-RESP)
           END-EXEC
           MOVE 0 TO WS-ERRORS
           MOVE MAP-ID TO WS-EDIT
           PERFORM EDIT-NUM-PARA
           IF NOT EDIT-OK
               ADD 1 TO WS-ERRORS
           END-IF
           MOVE MAP-COUNT TO WS-EDIT
           PERFORM EDIT-NUM-PARA
           IF NOT EDIT-OK
               ADD 1 TO WS-ERRORS
           END-IF
           MOVE MAP-YEAR TO WS-YEAR
           PERFORM EDIT-YEAR-PARA
           IF WS-ERRORS = 0
               PERFORM READ-PARA
           ELSE
               DISPLAY 'ERRORS ' WS-ERRORS
           END-IF.
       DONE-PARA.
           EXEC CICS RETURN END-EXEC.
       EDIT-NUM-PARA.
           MOVE 'N' TO WS-FLAG
           IF WS-EDIT = SPACES OR WS-EDIT = LOW-VALUES
               DISPLAY 'MISSING'
           ELSE
               IF WS-EDIT IS NUMERIC
                   MOVE 'Y' TO WS-FLAG
               ELSE
                   DISPLAY 'NOT A NUMBER'
               END-IF
           END-IF.
       EDIT-YEAR-PARA.
           IF WS-YEAR IS NOT NUMERIC
               ADD 1 TO WS-ERRORS
           ELSE
               IF WS-CC = 19 OR WS-CC = 20
                   CONTINUE
               ELSE
                   ADD 1 TO WS-ERRORS
                   DISPLAY 'WRONG CENTURY'
               END-IF
           END-IF.
       READ-PARA.
           EXEC CICS READ DATASET('DEMOFILE') INTO(WS-REC)
                RIDFLD(MAP-ID) RESP(WS-RESP)
           END-EXEC
           IF WS-RESP = DFHRESP(NOTFND)
               DISPLAY 'NOT FOUND'
           ELSE
               IF REC-STATUS = 'A'
                   DISPLAY 'ACTIVE'
               ELSE
                   DISPLAY 'NOT ACTIVE'
               END-IF
           END-IF
           IF MAP-NAME = WS-OLD-NAME
               DISPLAY 'SAME NAME'
           END-IF
           MOVE REC-PLAN TO WS-PLAN-X
           IF WS-PLAN-X IS NUMERIC AND PLAN-SPECIAL
               DISPLAY 'SPECIAL PLAN'
           END-IF
           IF WS-MODE = 'T'
               DISPLAY 'TEST MODE'
           END-IF.
