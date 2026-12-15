       IDENTIFICATION DIVISION.
       PROGRAM-ID. WITCHAIN.
      * For witgen.py: checks in a row, each of which ends the run when
      * it fails, as CardDemo's screens do.  One tests a field piece by
      * piece, one the verdict of a subprogram, one the order of a text;
      * the last thing is a WRITE that can fail.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WITMI.
           05  AMTI         PIC X(4).
           05  DATEI        PIC X(7).
           05  CODEI        PIC X(2).
       01  CHK-RESULT.
           05  CHK-SEV      PIC X(4).
           05  CHK-TEXT     PIC X(20).
       01  WS-REC           PIC X(13).
       01  WS-RESP          PIC S9(8) COMP.
       PROCEDURE DIVISION.
       MAIN-PARA.
           EXEC CICS RECEIVE MAP('WITM') INTO(WITMI)
           END-EXEC
           PERFORM CHECK-PARA
           PERFORM WRITE-PARA
           GO TO DONE-PARA.
       CHECK-PARA.
           IF AMTI (1:1) NOT = '-' AND '+'
               DISPLAY 'BAD SIGN'
               GO TO DONE-PARA
           END-IF
           IF AMTI (2:3) NOT NUMERIC
               DISPLAY 'BAD AMOUNT'
               GO TO DONE-PARA
           END-IF
           CALL 'CHKDATE' USING DATEI CHK-RESULT
           IF CHK-SEV NOT = '0000'
               DISPLAY 'BAD DATE'
               GO TO DONE-PARA
           END-IF
           IF DATEI (6:2) > '12'
               DISPLAY 'BAD MONTH'
               GO TO DONE-PARA
           END-IF
           IF CODEI NOT NUMERIC
               DISPLAY 'BAD CODE'
               GO TO DONE-PARA
           END-IF.
       WRITE-PARA.
           MOVE WITMI TO WS-REC
           EXEC CICS WRITE DATASET('OUT') FROM(WS-REC)
                RIDFLD(CODEI) RESP(WS-RESP)
           END-EXEC
           IF WS-RESP = DFHRESP(NORMAL)
               DISPLAY 'ACCEPTED'
           ELSE
               DISPLAY 'WRITE FAILED'
           END-IF.
       DONE-PARA.
           EXEC CICS RETURN END-EXEC.
