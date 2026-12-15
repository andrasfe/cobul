       IDENTIFICATION DIVISION.
       PROGRAM-ID. WITCOMM.
      * For witgen.py: a pseudo-conversational CICS program as they are
      * usually written.  It copies the communication area to a record
      * of its own with the length it was given, changes a field of the
      * record before its first PERFORM, and receives a map without
      * saying where to (CICS puts it in the map's input area, WITMI).
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-COMM.
           05  WS-FROM      PIC X(4).
           05  WS-USER      PIC X(8).
           05  WS-CONTEXT   PIC 9.
               88  FIRST-TIME   VALUE 0.
               88  REENTER      VALUE 1.
           05  WS-COUNT     PIC 9(3).
           05  WS-NOTE      PIC X(4).
       01  WITMI.
           05  OPTI         PIC X.
           05  AMTI         PIC X(3).
       01  WS-RESP          PIC S9(8) COMP.
       LINKAGE SECTION.
       01  DFHCOMMAREA.
           05  LK-BYTE      PIC X OCCURS 1 TO 200 TIMES
                            DEPENDING ON EIBCALEN.
       PROCEDURE DIVISION.
       MAIN-PARA.
           IF EIBCALEN = 0
               DISPLAY 'FIRST ENTRY'
           ELSE
               MOVE DFHCOMMAREA (1:EIBCALEN) TO WS-COMM
               IF NOT REENTER
                   SET REENTER TO TRUE
                   PERFORM SHOW-PARA
               ELSE
                   PERFORM READ-PARA
               END-IF
           END-IF
           EXEC CICS RETURN END-EXEC.
       SHOW-PARA.
           DISPLAY 'SCREEN SHOWN'.
       READ-PARA.
           EXEC CICS RECEIVE MAP('WITM') RESP(WS-RESP)
           END-EXEC
           IF OPTI = '1' AND WS-COUNT > 5
               DISPLAY 'MANY'
           ELSE
               DISPLAY 'FEW'
           END-IF.
